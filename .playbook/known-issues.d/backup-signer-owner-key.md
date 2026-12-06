## D16: the owner's backup signer key is committed (V9.6 closeout)

`scripts/backup_signers` now lists one ed25519 public key for the principal `studymap-backup`
with namespace `studymap-backup-manifest`. Fingerprint:
`SHA256:SchDyW9SZAinskj55ewvQ+y7pRqoN4YfrPw89zjXiYc`.

The owner supplied the key in chat on 2026-12-06. The private key never enters the repository,
CI or the EC2 host.

**Effect:** the deploy gate now accepts a manifest signed by this key, and only that. An unsigned
manifest, or one signed by any other key, is still refused.

**Regression test:** `test_committed_signers_are_well_formed_owner_keys` checks that every
committed line has the right principal, namespace and key type, and a 32-byte ed25519 key. A
malformed line would otherwise surface only at deploy time, as "every signature refused".

**Rotating the key:** a reviewed PR adds the new line and removes the old one. Never leave a
retired key listed.
