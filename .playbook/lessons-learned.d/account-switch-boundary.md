# Account switch: reset at one boundary, not per store (2026-12-10, PR 281)

- Client state that belongs to a signed-in person lives in many places (memory caches, page state,
  contexts above the router, localStorage). Clearing each one on an account change is a list that
  is never complete: five review rounds each found one more.
- Root fix: when a different person appears on a page that held someone's data, reload the page
  (drops all memory at once) and keep an owner key for browser-stored data (drops it on mismatch).
  Same person must not reload: logins create new tokens, so compare user ids, not tokens.
- Any async answer about a session (`/auth/me`, 401s) must be checked against the token it was
  asked with before it changes state or clears the token.
