# AC-DTASK-034

Covers: R-DTASK-019
Kind: generated-test

```gherkin
Given a postgres target (DMT_TEST_POSTGRES_DSN, a fresh schema; skipped when unset) and a project whose dmt_project.yml declares postgres: {extensions: [dmt_no_such_extension]} with one entity
When "dmt apply" runs
Then it exits 1, its output contains "dmt_no_such_extension", and it contains no line starting "could not create extension"

Given a database of the test's own on the DMT_TEST_POSTGRES_DSN server and a login role of its own, both with fresh names (created by the test and dropped at the end even when the test fails; skipped when it can't create them), the role given CREATE and USAGE on schema public and no right on the database, and a project whose target connects to that database as that role with schema public and whose dmt_project.yml declares postgres: {extensions: [pg_trgm]} with one entity
When "dmt apply" runs
Then it exits 1 and its output contains "could not create extension pg_trgm: the role needs the right to create it"
```
