# Current blockers

1. PR299-EVAL-AUTH remains REQUEST_CHANGES on bf997b6a4bfdb4aaa9ccc6c39ed6f7ea0bb07326; dependency-injected auth isolation and graph403 INVALID/FAILED/no aggregates required.
2. Redis stale writes, evidence projection continuation and HITL single-flight review parity need owner fixes before enabling these production paths.
3. PR298 integrated-push CI requires normal owner integration before exact resulting SHA can be observed. Code review is technically APPROVE; no integration performed by Codex.
4. Codex Draft PR301 and metric fix PR302 require independent Claude/agy review. No self approval/merge.

Safe full backend base run is no longer blocked:3582 passed116 skipped under no-egress local services. Optional/live tests remain skipped, not passing. See17-FULL-SUITE-ISOLATION.md.
