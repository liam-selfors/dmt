# AC-DTASK-035

Covers: R-DTASK-020
Kind: generated-test

```gherkin
Given DMT_TEST_POSTGRES_DSN (skipped when unset), a database of the test's own named "dmt-t-<suffix>" and a login role of its own named "Dmt_T_<suffix>" (fresh suffix; both created by the test with quoted names and dropped at the end even when the test fails; the test is skipped when it can't create them), the role given CREATE and USAGE on schema public of that database and no right on the database itself, a schema locked_<suffix> created by the test on which the role has only USAGE, and a project "shop" whose postgres target connects to that database as that role (dbname and user set in the profile) with schema public
When "dmt plan" and then "dmt apply" run with one entity customer (id bigint primary key)
Then the plan's output has no "create schema" step, the apply exits 0, the table public.customer exists, and a second "dmt plan --detailed-exitcode" exits 0
When the model adds an entity in schema fresh_<suffix> and "dmt apply" runs
Then it exits 1 and its stdout contains the line "the role needs the CREATE right on database \"dmt-t-<suffix>\" to create a schema: an administrator can run GRANT CREATE ON DATABASE \"dmt-t-<suffix>\" TO \"Dmt_T_<suffix>\", or create the schema first, after which dmt leaves it alone"
When the model instead adds an entity in schema locked_<suffix> and "dmt apply" runs
Then it exits 1 and its stdout contains "GRANT CREATE, USAGE ON SCHEMA locked_<suffix> TO \"Dmt_T_<suffix>\""
When the model is only customer again and dmt_project.yml sets defaults: {audit_schema: audit_<suffix>}, a schema that doesn't exist, and "dmt apply" runs
Then it exits 1 and its stdout contains "GRANT CREATE ON DATABASE \"dmt-t-<suffix>\""
```
