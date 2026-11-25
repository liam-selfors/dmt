# AC-CONF-007

Covers: R-CONF-003
Kind: generated-test

```gherkin
Given the project of AC-CONF-006 after one main run
When the loaded migration_planner module's plan is monkeypatched so that a call with previous not None returns the real plan with its steps replaced by the real first plan's first step, and main runs; then, with plan restored, the loaded integrity_tests module's run_tests is monkeypatched so that, when none of the given tests is for constraint fk_cf_order_cf_customer, it returns the real result with its results replaced by one TestResult named "t1" (unique_id entity.dmt_conformance.cf_note, kind "primary_key", constraint "pk_cf_note", mode "test", sql "select 1", status "fail", failures 2, sample [], message "bad rows"), and main runs
Then the first run returns 1 and prints "FAIL idempotent: second plan has 1 steps: " followed by that step's description and "SKIP valid_rows"; the second returns 1 and prints "FAIL integrity_tests: t1: fail bad rows", "PASS orphan" and "Conformance: 6/7 checks passed on duckdb (dev)"
```
