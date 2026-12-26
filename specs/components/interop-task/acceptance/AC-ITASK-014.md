# AC-ITASK-014

Covers: R-ITASK-009
Kind: generated-test

```gherkin
Given DMT_TEST_POSTGRES_DSN (skipped when unset), a database of the test's own on that server (a fresh name; created by the test and dropped at the end even when the test fails; the test is skipped when the role can't create databases), a project "shop" whose profile is a postgres output with the DSN of that database and a fresh schema s, pg_trgm created by the test in a fresh schema x of that database and a table s.t (id bigint primary key, label text) with the index ix_l USING gin (label gin_trgm_ops) qualified by pg_trgm's schema
When main(["import", "warehouse", "--project-dir", dir, "--schema", s, "--out", "models"]) runs
Then it returns 0, the written t model's index ix_l has postgres method gin and one opclass ending "gin_trgm_ops", and stderr has a line starting "note: extension pg_trgm is installed in schema"
```
