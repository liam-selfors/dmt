# AC-EXEC-009

Covers: R-EXEC-004
Kind: generated-test

`con` is a `connectors` DuckDB `Connection`; `slow` wraps it, delegating every attribute, except that `execute` sleeps 0.05 seconds before running a statement that starts with `CREATE TABLE core.`. The plan (dialect-core `BaseDialect`, audit_schema `dmt_meta`) has three steps: create table `core.a`, create table `core.b`, and a step whose SQL is `SELECT * FROM core.missing_xyz`.

```gherkin
Given dmt-logging configured json to a buffer, slow and that plan
When apply runs (BaseDialect has transactional_ddl true)
Then the result status is error; steps 1 and 2 have duration_ms between 40 and 5000; step 3 is error
And the buffer has one apply.step.error event with index 3 whose message starts with "step 3 " and contains "failed: "
And the dmt_audit row has status error, steps_total 3 and steps_succeeded 0 (the transaction rolled back steps 1 and 2)
```

```gherkin
Given audit_nodes("dmt_meta")
When their columns are read
Then dmt_audit's invocation_id, and dmt_deploy_lock's lock_name, invocation_id and acquired_at are nullable false, and every other column is nullable true
```
