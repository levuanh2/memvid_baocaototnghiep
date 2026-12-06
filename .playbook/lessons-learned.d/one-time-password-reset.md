## Account recovery: send a one-time link, never a password (V9.5 Phase I)

The V9.3 procedure had the operator set a random password and email it. The password then
existed in the operator's shell, the mail system and the user's inbox, and stayed valid until
the user changed it, with no in-app way to change it.

**Replacement:** `scripts.tao_link_dat_lai_mat_khau` prints a signed link with no server-side
state. It binds the user, `token_version` and a digest of the current hash. It lasts 30 min.
The token sits in the URL fragment, so it never appears in a request line or Referer.
`POST /auth/password-reset` writes with a compare-and-set on the old hash and bumps
`token_version`, so:
- a link works once, even under two concurrent submits;
- every session is signed out.

**Prevention:**
- Tests cover single use, revocation, tampering, expiry, salt separation from session tokens, NKS refusal, and the endpoint's single error code.
- No migration was needed. Prefer binding a one-time token to state that its use changes over adding a token table.

## A revocation check must be part of the write it guards (V9.5, #259 review)

The reset link was checked against `token_version`, then written with a compare-and-set on the
hash only. A logout-all landing between the read and the UPDATE did not stop the reset (Codex
P2). The UPDATE now also requires the token's `token_version`. Regression:
`test_logout_all_between_check_and_write_still_kills_the_link`.

Two other fixes from the same review:
- The token is removed from the URL on arrival, not after success. A failed or abandoned attempt
  left a live token in history.
- The CLI accepts only a bare https origin. `https://app@evil.example` would have sent the token
  to another site.

**Prevention:** every condition a token promises ("dies on logout-all") belongs in the same
statement that spends it.
