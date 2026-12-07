# known-issues.d

One file per change, for example `hitl-fail-closed.md`. Each file holds the entries that
change adds to the known-issues log.

**Why:** every PR used to append to the end of `../known-issues.md`. When one PR merged, every
other open PR conflicted at the same spot. GitHub runs no CI on a conflicting PR, and each
resolution made a new SHA, which needed CI and review again (V9.6).

**Rules:**
- A PR adds its own file here and does not edit `../known-issues.md`.
- Read `../known-issues.md` first, then every file here.
- Entries already in `../known-issues.md` stay where they are.
