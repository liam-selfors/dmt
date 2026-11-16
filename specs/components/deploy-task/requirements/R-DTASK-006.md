# R-DTASK-006

**R-DTASK-006** — `dmt test` MUST compile, resolve each selected entity's modes with `dialect-core` `resolve_enforcement` (strict false), build tests with `integrity-tests` `build_tests(..., include_native=--all)`, run them, print `PASS <name>`, `FAIL <name> (<n> violating rows)` or `ERROR <name>: <message>` per test and `Tests: <p> passed, <f> failed, <e> errored`, write `run_results.json`, and return 1 when the run status is `fail`, else 0.
