# AC-DTASK-035

Covers: R-DTASK-020
Kind: generated-test

```gherkin
Given DMT_TEST_POSTGRES_DSN (skipped when unset), a database of the test's own on that server and a login role of its own, both with fresh names (created by the test and dropped at the end even when the test fails; the test is skipped when it can't create them), the role given CREATE and USAGE on schema public of that database and no right on the database itself, and a project "shop" whose postgres target connects to that database as that role with schema public
When "dmt plan" and then "dmt apply" run with one entity customer (id bigint primary key) in schema public
Then the plan's output has no "create schema" step, the apply exits 0, and the table public.customer exists
When the model adds an entity in schema fresh_<suffix> and "dmt apply" runs
Then it exits 1 and its output contains "the role needs the CREATE right on database" and "GRANT CREATE ON DATABASE"
```
