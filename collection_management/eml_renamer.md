# eml_renamer.py

Renames `.eml` files (typically, individual e-mails exported manually from Thunderbird) so that they sort by date and can be recognised by name:

    YYYY-MM-DD HHhMM Subject [sender@example.com].eml

Date, subject and sender come from each message's headers. Only file names are changed, not file contents, and files stay in their folders.

> **Warning:** this script is only marginally tested. Use it at your own risk, and work on a copy of your mail or make a backup first. There is no undo.

## Usage

Requires Python 3, no third-party packages.

    python3 eml_renamer.py [-h] [-r] [--dry-run] directory

| Option | Effect |
|---|---|
| `-r`, `--recursive` | Also process all subdirectories |
| `--dry-run` | Only show the planned renames, without prompting |
| `-h`, `--help` | Show help |

Without `--dry-run`, the script asks whether to do a dry run. Only `n` or `no` starts the real renaming (after one more press of Enter). Any other answer is a dry run.

Recommended procedure:

1. Back up the folder.
2. Run with `--dry-run` and check the proposed names.
3. Run again without it, answer `no`, and keep the output as a record of old and new names.

## What happens to names

- Subjects are cut to 80 characters.
- Control characters are removed, and characters that are problematic on some filesystems are replaced: `<` `>` become `[` `]`, `:` becomes `-`, `"` becomes `'`, `*` becomes `x`, and `/ \ | ?` become `_`.
- The name is limited to 255 bytes in UTF-8.

## Edge cases and limitations

**Stops or skips**

- **An invalid `Date` header crashes the whole run** (for example `Date: yesterday`). This happens during scanning, so no files have been renamed yet. Move the offending file elsewhere and run again. The error message shows the bad date but not the file name.
- A file that cannot be read also stops the run during scanning.
- Files without a `Date` header are left unchanged. They are counted as "e-mail decode errors" but not listed.
- If the target name already exists, the file is skipped. This can happen with duplicates, or with messages sharing minute, subject and sender. **A dry run does not predict these skips.**
- Files whose names already start with `YYYY-MM-DD HHhMM` are assumed to be done and are skipped, whatever follows.
- Very long paths, particularly on Windows, may make a rename fail. The error is printed and the script continues.
- Printing unusual characters may fail on some consoles. During a real run this could stop the script with only part of the files renamed.

**Names that may look odd or be wrong**

- Times are in the time zone given in each message, not converted to yours. Messages from different time zones may therefore sort out of order.
- Non-ASCII text that is not properly MIME-encoded in the subject may turn into `�` characters.
- An unknown character set can leave the raw encoded text in the name (such as `=_foo_q_abc_=`).
- Subjects mixing encoded and plain text may get extra spaces.
- A subject folded over several lines with a tab may have words joined (`onetwo`).
- A missing subject leaves a double space, and a missing sender gives `[]`.
- With long subjects in multi-byte scripts, the 255-byte limit can cut off part or all of the sender.
