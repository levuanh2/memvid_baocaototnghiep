# Appendix D • LOCAL evidence
Product pin `96817c0f0498d1498642b08c95440bf780068878`. Historical runs on 2026-12-26 UTC, 18:12–18:15 and 18:19–18:20. Linux x64, Python 3.12.16, pytest 9.2.0, PostgreSQL 19, SQLite, Redis 6.2.14, FAISS, Node 24.24.0, Vite 7.3.8 and Chromium 158.0.8127.0. 3 scoped PASS (D05, D16, D20), 1 PARTIAL (D18), 3 controlled or observed FAIL (D04, D12, D19). No full E2E or real model evaluation.

|Case|TFR|Level|Status|Observation and boundary|
|---|---|---|---|---|
|D04|TFR03|Graph + API|FAIL|Independent x² and sin(x) questions, fixed nonempty polynomial evidence. A deliberately unsupported mock attribution passed as VERIFIED_PROVENANCE with RAG_EVIDENCE_GATE=1 and Redis off. Gate defaults off. Redis-on exploratory control stopped before generation with unknown index version.|
|D05|TFR04|Graph + SQLite + UI fixture|PASS|A persisted, B missing, done with degraded flag. SummaryPane showed warning and A on readback. Separate cancellation checks.|
|D12|TFR05, TFR07|Routed UI + separate API|FAIL|Selected map section then generic practice navigation required document reselection and defaulted to entire document. Manual selection sent the intended section. Separate API test verified persisted document, section and chunks.|
|D16|TFR08|API + DB|PASS|Wrong, seeded partial and correct produced mastery 0.25 and only two relevant chunks. Controlled guide input and persisted output matched the weak topic.|
|D18|TFR02, TFR08|API + Redis + FAISS|PARTIAL|Logical exclusion passed. Warm caches missed after soft delete, explicit query 403 and document/chunks 404. Direct unfiltered FAISS still returned one hit. Physical removal unproven and not claimed.|
|D19|TFR03, TFR08|Routed UI + separate API|FAIL|Both source counts were inert spans. No navigation or reader after clicks. Injected ReaderPane citation separately scrolled to 70 over duplicate 2 and cleared invalid highlight. Other-owner and deleted denials checked separately.|
|D20|TFR08|API + DB|PASS|Reviewed advanced step 0 to 1 and due date by one day. Attempts, answers and mastery rows unchanged at 2/4/3. New practice on same item yielded 3/5/4, 100% after 0%, original result unchanged, delta +1 against diagnostic.|

D12 and D19 used the actual Vite-built App, BrowserRouter and providers with mocked authentication and APIs. D04 used a controlled provider with the gate enabled despite its default-off setting. Findings describe tested paths only. No historical regression or deployment inference. The filtered log combines prior JUnit names with selected browser and backend observations. Assertions in individual tests can pass while the routed criterion fails.

## Replay instructions
Sanitized derivative, statically checked only. No new execution. Session values are generated at runtime, fixture identity is minimal, screenshots and verbose payload logging removed. D18 includes the supplemental physical read. Run in a fresh single-user disposable Linux environment without credentials or production data. Copy this evidence directory as candidate beside a separate, clean checkout named pin at the product SHA above. Run the commands from their parent directory. Reserve loopback ports 55493 and 56389. The database uses local trust for that disposable environment. Stage dependencies from approved caches, then disconnect external networking before replay.

```bash
(cd candidate && sha256sum -c SHA256SUMS)
mkdir infra
uv venv --python 3.12 infra/env
uv pip install --python infra/env/bin/python -r candidate/requirements.txt
(cd infra && npm install --ignore-scripts @embedded-postgres/linux-x64@19.0.0-beta.20 @sparticuz/chromium@158.0.1 playwright-core@1.66.1)
(cd pin/FE && npm ci --ignore-scripts)
bash candidate/replay.sh
```

D04 and the isolated source-click assertion in `ui.mjs` are expected to exit nonzero on this pin. The independent ReaderPane probe in `views.mjs` is expected to pass. The handoff names swap the original two script names without changing their contents. The D05 summary check runs before the isolated source clicks in `ui.mjs`. Inspect routes.mjs observations for both source clicks, the document picker and scope reset. Its assertions cover the manual payload. The runner returns nonzero if any negative check fails. Keep generated runtime files local.
