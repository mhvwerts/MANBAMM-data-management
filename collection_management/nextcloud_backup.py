#!/usr/bin/env python3
"""
One-way, manual Nextcloud backup over WebDAV.

Only downloads new or changed files (compares size + modification time).
Never deletes anything locally, so files removed on the server stay in your backup.

Requires:  pip install requests

Examples
--------
# Your own account (use an App Password: Settings > Security > Devices & sessions)
python nextcloud_backup.py --server https://cloud.example.com --user alice \
    --path /Documents --dest ~/backups/nextcloud-documents

# A public share link (https://cloud.example.com/s/AbCdEf123)
python nextcloud_backup.py --public-link https://cloud.example.com/s/AbCdEf123 \
    --dest ~/backups/shared-folder

# A public share link without a password (no prompt)
python nextcloud_backup.py --public-link https://cloud.example.com/s/AbCdEf123 \
    --no-passwd --dest ~/backups/shared-folder

Password: set env var NC_PASSWORD, otherwise you'll be prompted.
(For public links, the password is the share password; leave empty if none.)
"""

import argparse
import getpass
import os
import sys
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

PROPFIND_BODY = """<?xml version="1.0" encoding="utf-8"?>
<d:propfind xmlns:d="DAV:">
  <d:prop>
    <d:resourcetype/>
    <d:getcontentlength/>
    <d:getlastmodified/>
  </d:prop>
</d:propfind>"""

DAV = "{DAV:}"
MTIME_TOLERANCE = 2  # seconds


def make_session(auth):
    s = requests.Session()
    s.auth = auth
    retry = Retry(
        total=5,
        backoff_factor=1.5,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=None,  # retry PROPFIND too
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.mount("http://", HTTPAdapter(max_retries=retry))
    s.headers["User-Agent"] = "nc-backup-script/1.0"
    # Nextcloud's public-share WebDAV endpoint can reject requests without this
    s.headers["X-Requested-With"] = "XMLHttpRequest"
    return s


def build_target(args):
    """Return (root_webdav_url, (user, password))."""
    password = os.environ.get("NC_PASSWORD")

    if args.public_link:
        u = urlparse(args.public_link)
        if "/s/" not in u.path:
            sys.exit("Public link should look like https://host/s/TOKEN")
        prefix, token = u.path.split("/s/", 1)
        token = token.strip("/").split("/")[0]
        # Strip a trailing /index.php from the prefix, if present
        if prefix.endswith("/index.php"):
            prefix = prefix[: -len("/index.php")]
        server = f"{u.scheme}://{u.netloc}{prefix}"
        if args.no_passwd:
            password = ""  # share has no password: never prompt, ignore NC_PASSWORD
        elif password is None:
            password = getpass.getpass("Share password (empty if none): ")
        # Newer Nextcloud versions use /public.php/dav/files/TOKEN/, older ones /public.php/webdav/
        roots = [
            f"{server}/public.php/dav/files/{quote(token)}/",
            f"{server}/public.php/webdav/",
        ]
        return roots, (token, password)

    if not (args.server and args.user):
        sys.exit("Provide either --public-link, or --server and --user.")
    if password is None:
        password = getpass.getpass(f"Password / app password for {args.user}: ")
    path = args.path.strip("/")
    root = f"{args.server.rstrip('/')}/remote.php/dav/files/{quote(args.user)}/"
    if path:
        root += quote(path) + "/"
    return [root], (args.user, password)


def pick_root(session, roots):
    """Try each candidate WebDAV root and return the first one that answers."""
    codes = []
    for root in roots:
        try:
            r = session.request(
                "PROPFIND", root, data=PROPFIND_BODY,
                headers={"Depth": "0", "Content-Type": "application/xml"}, timeout=60,
            )
        except requests.RequestException as e:
            print(f"[INFO] {root} -> {e}", file=sys.stderr)
            continue
        if r.status_code in (200, 207):
            return root
        print(f"[INFO] {root} -> HTTP {r.status_code}", file=sys.stderr)
        codes.append(r.status_code)
    hint = ""
    if 401 in codes:
        hint = (
            "\nGot 401: check credentials. For public links, make sure the link is a real "
            "public share (opens without logging in) and the token is correct."
        )
    elif 404 in codes:
        hint = "\nGot 404: check the server URL / link, and that the share still exists."
    sys.exit("Could not access the WebDAV endpoint." + hint)


def list_dir(session, root_url, rel):
    """List one directory level. Returns list of (name, is_dir, size, mtime)."""
    url = root_url if not rel else root_url + quote(rel) + "/"
    r = session.request(
        "PROPFIND", url, data=PROPFIND_BODY,
        headers={"Depth": "1", "Content-Type": "application/xml"}, timeout=60,
    )
    if r.status_code == 401:
        sys.exit("Authentication failed (401). Check credentials / app password.")
    if r.status_code == 404:
        sys.exit(f"Not found (404): {url}")
    r.raise_for_status()

    root_path = unquote(urlparse(root_url).path).rstrip("/")
    here = rel.strip("/")
    entries = []

    for resp in ET.fromstring(r.content).findall(f"{DAV}response"):
        href = unquote(urlparse(resp.findtext(f"{DAV}href")).path)
        rel_path = href[len(root_path):].strip("/") if href.startswith(root_path) else None
        if rel_path is None or rel_path == here:
            continue  # the directory itself

        prop = resp.find(f"{DAV}propstat/{DAV}prop")
        if prop is None:
            continue
        is_dir = prop.find(f"{DAV}resourcetype/{DAV}collection") is not None
        size = int(prop.findtext(f"{DAV}getcontentlength") or 0)
        lm = prop.findtext(f"{DAV}getlastmodified")
        mtime = parsedate_to_datetime(lm).timestamp() if lm else None
        entries.append((rel_path.split("/")[-1], is_dir, size, mtime))
    return entries


def up_to_date(local: Path, size, mtime):
    try:
        st = local.stat()
    except FileNotFoundError:
        return False
    if st.st_size != size:
        return False
    return mtime is None or abs(st.st_mtime - mtime) <= MTIME_TOLERANCE


def download(session, root_url, rel, local: Path, mtime):
    url = root_url + quote(rel)
    tmp = local.with_name(local.name + ".part")
    with session.get(url, stream=True, timeout=(15, 120)) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 256):
                f.write(chunk)
    if mtime is not None:
        os.utime(tmp, (mtime, mtime))
    os.replace(tmp, local)  # atomic: no half-written files in the backup


def human(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


def main():
    ap = argparse.ArgumentParser(description="One-way Nextcloud WebDAV backup")
    ap.add_argument("--server", help="e.g. https://cloud.example.com")
    ap.add_argument("--user")
    ap.add_argument("--path", default="/", help="Remote folder to back up (default: /)")
    ap.add_argument("--public-link", help="Public share link, e.g. https://host/s/TOKEN")
    ap.add_argument("--no-passwd", action="store_true",
                    help="Public link has no password: don't prompt for one")
    ap.add_argument("--dest", required=True, help="Local backup folder")
    ap.add_argument("--dry-run", action="store_true", help="Show what would be downloaded")
    args = ap.parse_args()
    if args.no_passwd and not args.public_link:
        ap.error("--no-passwd can only be used together with --public-link")

    dest = Path(args.dest).expanduser().resolve()
    dest.mkdir(parents=True, exist_ok=True)

    roots, auth = build_target(args)
    session = make_session(auth)
    root_url = pick_root(session, roots)
    print(f"Using WebDAV endpoint: {root_url}")

    stats = {"downloaded": 0, "skipped": 0, "failed": 0, "bytes": 0}
    start = time.time()
    stack = [""]

    while stack:
        rel_dir = stack.pop()
        try:
            entries = list_dir(session, root_url, rel_dir)
        except requests.RequestException as e:
            print(f"[ERROR] listing '{rel_dir or '/'}': {e}", file=sys.stderr)
            stats["failed"] += 1
            continue

        for name, is_dir, size, mtime in entries:
            if name in ("", ".", "..") or "/" in name or "\\" in name:
                continue
            rel = f"{rel_dir}/{name}" if rel_dir else name
            local = (dest / rel).resolve()
            if dest not in local.parents and local != dest:
                print(f"[SKIP] suspicious path: {rel}", file=sys.stderr)
                continue

            if is_dir:
                if not args.dry_run:
                    local.mkdir(parents=True, exist_ok=True)
                stack.append(rel)
                continue

            if up_to_date(local, size, mtime):
                stats["skipped"] += 1
                continue

            print(f"[GET] {rel}  ({human(size)})")
            if args.dry_run:
                stats["downloaded"] += 1
                stats["bytes"] += size
                continue
            try:
                local.parent.mkdir(parents=True, exist_ok=True)
                download(session, root_url, rel, local, mtime)
                stats["downloaded"] += 1
                stats["bytes"] += size
            except (requests.RequestException, OSError) as e:
                print(f"[ERROR] {rel}: {e}", file=sys.stderr)
                stats["failed"] += 1

    verb = "would download" if args.dry_run else "downloaded"
    print(
        f"\nDone in {time.time() - start:.0f}s: {verb} {stats['downloaded']} files "
        f"({human(stats['bytes'])}), {stats['skipped']} unchanged, {stats['failed']} errors."
    )
    sys.exit(1 if stats["failed"] else 0)


if __name__ == "__main__":
    main()
