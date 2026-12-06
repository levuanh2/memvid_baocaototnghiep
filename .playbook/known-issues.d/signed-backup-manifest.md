## Backup gate trusted manifests any host root could write (D16, signed V9.6)

**Symptom (owner decision D16):** the pre-migration gate read a manifest and reports written on
the EC2 host. Root on the host could fabricate a fresh, self-consistent set, and the gate passed
it.

**Fix:** manifest version 2 binds the Storage `manifest.jsonl` and `summary.json` sha256 and the
EC2 archive sha256, next to the dump sha256. `check` verifies `<manifest>.sig` with
`ssh-keygen -Y verify` (principal `studymap-backup`, namespace `studymap-backup-manifest`)
against the committed `scripts/backup_signers`. The file ships with no key, so every deploy is
refused until the owner adds a public key through a reviewed PR. The bytes verified are the bytes
parsed.

**Regression tests (`test_backup_gate.py`, CI only: ssh-keygen is not allowed on the dev
machine):** unsigned, changed after signing, unlisted key, wrong namespace, wrong principal, no
signer configured, signers file missing, ssh-keygen unavailable, a self-consistent replacement
Storage run, a replacement archive with its own sidecar, and a version 1 manifest. Content-tamper
tests re-sign after editing, so they fail on content, not on the signature.

**Prevention:** a gate's trust anchor must be something the party it guards against cannot
write.

**V9.6 round 2 (Codex #264 P3):** `check` no longer accepts `--signers` or `--signature`. The
committed `scripts/backup_signers` and the adjacent `.sig` are the only trust anchor, so no
invocation can point the gate at another key list. Tests patch `backup_gate.SIGNERS`.
Regression: `test_the_cli_offers_no_signer_or_signature_override`.
