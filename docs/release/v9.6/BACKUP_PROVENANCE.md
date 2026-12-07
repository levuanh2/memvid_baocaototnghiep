# Signed backup manifest (V9.6, D16)

## What changes

`scripts/backup_gate.py check` runs in `deploy.sh` before any migration. It now refuses unless
`release-backup.json` has a valid OpenSSH signature. That signature is in
`release-backup.json.sig`, made by a key listed in `scripts/backup_signers`.

The manifest is now version 2. It binds the content it names:

- the PostgreSQL dump sha256 (already in version 1);
- the sha256 of the Storage run's `manifest.jsonl` and `summary.json`;
- the EC2 archive sha256.

Before V9.6, someone with root on the EC2 host could build a fake set that was consistent with
itself: a dump, a report, a Storage run and an archive with a matching `.sha256`. The gate
accepted it. Now that set also needs a signature from a key that never lives on the host.

## Trust anchor

- **Signers file:** `scripts/backup_signers` is committed to the repository, so adding or removing
  a signer goes through a reviewed PR. `deploy.sh` refuses a working tree with local edits, so
  changing the file on the host stops the deploy.
- **Shipped state:** the file lists no key. **Every deploy is refused until the owner adds one.**
  This fail-closed state is deliberate.
- **Principal and namespace:** the principal is `studymap-backup`. The namespace is
  `studymap-backup-manifest`, so a signature made for another purpose does not verify.

## Owner setup (once, on the owner's own machine, not the EC2 host)

```bash
ssh-keygen -t ed25519 -C studymap-backup -f ~/.ssh/studymap_backup   # passphrase recommended
cat ~/.ssh/studymap_backup.pub
```

Open a PR that adds one line to `scripts/backup_signers`:

```
studymap-backup namespaces="studymap-backup-manifest" ssh-ed25519 AAAA... owner-laptop
```

The line holds only the public key. The private key is never committed, never copied to the
host, and never pasted in chat.

## Every release

1. Take the three backups and run `backup_gate.py record` on the host, as in
   `docs/release/v9.5/DEPLOY_BACKUP_GATE.md`. This writes a version 2 manifest.
2. Copy `release-backup.json` to the signer's machine **as bytes** (`scp`, not copy and paste).
   Check it before signing:
   - `project_ref` and `release_sha` are the production ref and the merge commit being deployed;
   - `postgres.sha256` equals `sha256sum` of the dump on the machine that took it;
   - `storage.manifest_sha256` and `storage.summary_sha256` equal `sha256sum` of those two files
     in the Storage run on the machine that took it.
3. Sign it:
   ```bash
   ssh-keygen -Y sign -f ~/.ssh/studymap_backup -n studymap-backup-manifest release-backup.json
   ```
   This writes `release-backup.json.sig`.
4. Copy `release-backup.json.sig` next to the manifest on the host. Then run the deploy.

Any change to the manifest after signing makes the gate refuse. That includes one byte, a
different line ending, or a re-record.

## Refusals and their meaning

| Gate message | Meaning |
|---|---|
| `no backup signer is configured in backup_signers` | the owner has not added a key yet |
| `backup manifest is not signed (no release-backup.json.sig)` | step 3 or 4 was skipped |
| `backup manifest signature is not valid for a configured signer` | the manifest changed after signing, or another key, principal or namespace signed it |
| `ssh-keygen could not run ...` | OpenSSH 8.1+ is missing on the host |
| `manifest version is not 2` | the manifest was recorded by the old gate; re-record it |
| `Storage backup differs from the one recorded` / `EC2 archive differs ...` | the files changed after the manifest was recorded |

## Limits

- **The signature attests what the signer checked.** A signer who signs without step 2 adds
  little.
- **The EC2 archive is made on the host.** Its provenance is only as good as the host was when
  the backup ran. The signature still stops a later swap.
- **Root on the host can still edit `deploy.sh` or the gate itself.** That shows as a dirty tree,
  which `deploy.sh` refuses, unless the attacker also edits that check. The signature raises the
  bar for operator mistakes and for partial compromise. It does not defend against full,
  persistent control of the deploy host.
- **Test coverage:**
  - `ssh-keygen` is blocked by the shell allowlist on the development machine, so the signature
    tests did not run locally.
  - CI runs them. The module raises if `ssh-keygen` is missing while `CI` is set, so they cannot
    be skipped there.
