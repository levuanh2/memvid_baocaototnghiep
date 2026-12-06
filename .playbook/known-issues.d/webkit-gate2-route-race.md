## WebKit Gate 2 export test: route handler raced `unrouteAll` (V9.6 closeout)

**Symptom:** CI run 47669046623 on `1f1e71c` (#198) failed Fixture Smoke (WebKit) with "FAIL new
flaky". In `exact-branch-artifact-gates.spec.js`, "Gate 2 capture…", the **second**
`capturePdfRequest` (`map_and_outline`) waited 30 s for the export request and the dialog showed
`Load failed`. It passed on retry. The same tree passed WebKit on `58109fa`, so this was not a
code regression, but it was a real race in the test and not noise.

**Root cause (test, read from the Playwright trace):**
1. The first call's route handler set `requestBody` **before** `await route.fulfill(...)`. The
   poll saw `requestBody` and the test moved on while the fulfill was still in flight.
2. The second call's `page.unrouteAll({ behavior: "wait" })` ran during that fulfill. The trace
   logs `Route is already handled!`. The pending job-status GET for `gate-map` was left
   unrouted and hit `localhost:8080`, giving connection refused.
3. Interception was re-armed (`setNetworkInterceptionPatterns` with both globs) before `goto`.
   But WebKit did not intercept the next `POST /mindmaps/fixture-map-a/exports`. It went to
   the absent backend, `Could not connect to localhost: Connection refused`, and the app
   showed "Load failed".

**Fix:** both route handlers set their flag only **after** `route.fulfill` resolves. The poll
waits for the export POST *and* the job-status GET to be served, so no handler is in flight
when the next call runs `unrouteAll`. The assertions are unchanged.

**Regression note:** if this test fails again on WebKit with `Load failed`, open the trace and
look for `Route is already handled!` or an unrouted request to `localhost:8080`. Do not add
retries or raise the timeout.

**Prevention:** in a route handler, record "seen" state only after `await route.fulfill()`.
Before `unrouteAll` or re-routing, wait for every request that is expected to be handled.
