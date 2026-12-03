# nextcloud_backup.py

**Experimental! Use at your own risk! Only marginally tested.**

A small Python script for manual, one-way backups of a Nextcloud folder over WebDAV. It runs only when you run it: no sync client, no background process.

## Features

- Pulls files from your own Nextcloud account or from a public share link
- Incremental: downloads only new or changed files (compares size and modification time)
- Preserves the server's modification times on downloaded files
- Safe writes: downloads to a `.part` file and renames it when complete
- Never deletes anything locally, so files removed on the server stay in your backup
- Retries on network errors and continues past individual file failures
- `--dry-run` mode to preview what would be downloaded

## Requirements

- Python 3.8 or newer
- The `requests` library

```
pip install requests
```

## Usage

### Your own account

Use an **app password** (Nextcloud → Settings → Security → Devices & sessions), not your main password. If you use two-factor authentication, an app password is required.

```
python nextcloud_backup.py --server https://cloud.example.com --user alice \
    --path /Documents --dest ~/backups/nextcloud-documents
```

### A public share link

```
python nextcloud_backup.py --public-link https://cloud.example.com/s/AbCdEf123 \
    --dest ~/backups/shared-folder
```

For a public link that has no password, add `--no-passwd` so the script doesn't prompt:

```
python nextcloud_backup.py --public-link https://cloud.example.com/s/AbCdEf123 \
    --no-passwd --dest ~/backups/shared-folder
```

### Password handling

The password is read from the `NC_PASSWORD` environment variable. If it is not set, you are prompted. For public links this is the share password; leave it empty if the share has none.

```
export NC_PASSWORD='your-app-password'
python nextcloud_backup.py ...
```

## Options

| Option | Description |
|---|---|
| `--server URL` | Base URL of your Nextcloud, e.g. `https://cloud.example.com` (include any subfolder, e.g. `https://example.com/nextcloud`) |
| `--user NAME` | Your Nextcloud username |
| `--path PATH` | Remote folder to back up (default: `/`) |
| `--public-link URL` | Public share link of the form `https://host/s/TOKEN` (use instead of `--server`/`--user`) |
| `--no-passwd` | The public link has no password: skip the password prompt (only valid with `--public-link`; ignores `NC_PASSWORD`) |
| `--dest DIR` | Local backup folder (required; created if missing) |
| `--dry-run` | List what would be downloaded without writing anything |

The script exits with code `0` on success and `1` if any file or folder failed, so it is easy to chain in other scripts.

## How it works

1. The remote folder is listed with WebDAV `PROPFIND` requests, one directory level at a time.
2. For each file, the local copy is considered up to date if its size matches and its modification time is within 2 seconds of the server's.
3. Anything else is downloaded to `<name>.part`, given the server's modification time, then atomically renamed into place.

## Limitations

- **Not versioned.** If a file changes on the server, the local copy is overwritten. Files deleted on the server are kept locally and never pruned.
- **Change detection is metadata-based.** A file modified without changing size or modification time would be missed (rare in practice).
- **No resume for partially downloaded files.** An interrupted file is re-downloaded from the start on the next run.
- **Sequential downloads.** One file at a time, so very large shares take a while on the first run.
- Not tested against every Nextcloud version or configuration. Try `--dry-run` first.

## Troubleshooting

- **401 error:** Check the username and app password. For public links, check the share password.
- **404 error:** Check `--server` (including any subfolder), `--user` and `--path`. Paths are case-sensitive.
- **Certificate errors:** Fix the server's certificate rather than disabling verification. The script does not offer an insecure mode.

## Suggestions for further development

- **Dated snapshots:** Back up into a new folder per run (e.g. `2026-12-03/`), using hardlinks to the previous snapshot for unchanged files. This gives versioned history without duplicating data.
- **Optional pruning:** A `--prune` flag to remove local files that no longer exist on the server, ideally moving them to a `.deleted/` folder first rather than deleting outright.
- **Integrity checks:** Compare ETags or checksums (Nextcloud can expose checksums via `oc:checksums`) to detect changes that size and modification time miss, plus a `--verify` mode for existing backups.
- **Resumable downloads:** Use HTTP `Range` requests to continue interrupted `.part` files.
- **Parallel downloads:** A small thread pool to speed up shares with many files.
- **Include/exclude filters:** Glob patterns like `--exclude '*.tmp'` or `--include 'Photos/**'`.
- **Config file:** A TOML or INI file for multiple named backup jobs, so you can run `nextcloud_backup.py --job documents`.
- **Credential storage:** Read the app password from the system keyring or a `.netrc` file instead of an environment variable.
- **Bandwidth limit:** A `--limit-rate` option for backups over slow or shared connections.
- **Logging and notifications:** Write a log file and optionally send a summary by email or push notification when a run finishes or fails.
- **Progress display:** A progress bar for large files and an overall counter.
- **Packaging:** Ship it as an installable command via `pyproject.toml`, and add a few tests against a mocked WebDAV server.
