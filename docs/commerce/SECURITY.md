# SOVEN Commerce: security and backups

## What protects what

| Threat | Protection | Stops it? |
|---|---|---|
| An agent, job or script tries to approve its own request | Decisions are signed with a key locked by the owner's passphrase. SOVEN holds only the half that checks signatures | Yes, as long as it doesn't have the passphrase or change the settings or code |
| An approval is reused, stretched or applied to something else | Each is tied to one exact action, amount and mode, works once, and expires | Yes |
| A bug or script writes an "approved" row into the database | The signature is checked on use; database rules block reopening or editing | Yes |
| A request hides text on the owner's screen | Control characters are refused; facts are shown before the requester's words | Yes |
| Something is going wrong right now | `pause` stops jobs and approved actions, even in a running process. Only the owner's key resumes | Yes, for anything not already sent |
| Lost disk or computer | Encrypted copies in a folder you choose | Only if that folder is on another device |
| Backup drive stolen | Backups open only with the backup key **and** its passphrase | Yes |
| An old backup brings a spent approval back to life | A restored database starts paused with open approvals expired | Yes |

## Limits

**None of this protects against someone who controls the machine, the running
Python process, the settings or the database file.** They could change the
code, swap the public key, remove database rules, or capture the passphrase as
it is typed. Those are protected by the machine's own security: a private
account, disk encryption, updates, and two-factor login on GitHub, Shopify,
email and the hosting provider.

Also:
- The audit trail shows edited or missing records, but not the newest ones
  being cut off.
- The database and local backups are not encrypted, only private to your user
  account. Use full-disk encryption.
- A limit applies to each action, not to a day or month. Every one still needs
  your passphrase.
- Phase 4 must check the approval's signature again at the moment it sends an
  order, and confirm the order and address haven't changed in Shopify.

## Set up (once)

    pip install -r requirements.txt -r requirements-commerce.txt
    python -m soven.commerce setup-owner

It saves the public key in `.env`. The locked key goes to
`~/.config/soven/commerce-owner.key.age`, outside the repository. If you lose
the passphrase, delete that file and run it again; open requests must be
approved again.

To test your passphrase at any time: `python -m soven.commerce check-owner`. It
only says whether it works; the passphrase is never stored or logged. If SOVEN
says the public key is missing or wrong, `check-owner --fix` saves the right one.

## Encrypted backups

    database -> checked copy -> encrypted with your public key -> your folder

1. Plug in a drive, then make the backup key **on a different drive**, or move
   it to one afterwards: `python -m soven.commerce backup-key --to <file>`
2. Put the two lines it prints in `.env`, with `COMMERCE_BACKUP_DIR` set to an
   existing folder on the backup drive.
3. `python -m soven.commerce backup`. After that it runs daily with `run-due`,
   keeps the newest 14, and `status` warns when a copy is over two days late.

SOVEN uploads nothing. If the folder is synced by iCloud, Dropbox or similar,
the encrypted file will be uploaded by that program, so that is your decision.
The files use the public age format and also open with the standard `age` tool.

Keep two copies of the backup key, and its passphrase in a password manager.
**Without both, the backups can't be opened by anyone.**

For a rented server (Phase 3), the plan is to pull: your own computer copies the
encrypted files down over SSH. The server then has no way to reach or delete the
older copies.

## Restore

    python -m soven.commerce restore <file> --key <backup key file> --to <new file>

It checks the file, the records, the audit trail and the mode, and never
replaces an existing database. Commerce starts **paused**: compare orders since
the backup with Shopify and the supplier, then run `resume`. The tests do real
restores; do one yourself with your own key before relying on it, and again every
few months.

## If a credential leaks

Revoke it where it was issued first (deleting it from a file or from git isn't
enough), then `pause`, issue a new one, check that service's activity log, and
write down what happened.
