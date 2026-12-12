# Current blockers

1. PR299-EVAL-AUTH remains REQUEST_CHANGES on c7ea9be3fe8fa4291b6fc51ad7d727474fa80023; dependency-injected auth isolation and graph403 INVALID/FAILED/no aggregates required.
2. Redis stale writes, evidence projection continuation and HITL single-flight review parity need owner fixes before enabling these production paths.
3. PR298 integrated-push CI requires normal owner integration before exact resulting SHA can be observed. Code review is technically APPROVE; no integration performed by Codex.
4. Codex Draft PR301 and metric fix PR302 require independent Claude/agy review. No self approval/merge.

Safe full backend base run is no longer blocked:3582 passed116 skipped under no-egress local services. Optional/live tests remain skipped, not passing. See17-FULL-SUITE-ISOLATION.md.
