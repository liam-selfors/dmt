# AC-ITASK-014

Covers: R-ITASK-009
Kind: generated-test

```gherkin
Given a project "shop" whose profile is a postgres output with dsn DMT_TEST_POSTGRES_DSN and a fresh schema s (skipped when the variable is unset), with pg_trgm installed (created by the test in a fresh schema x when it isn't installed, and then dropped at the end) and a table s.t (id bigint primary key, label text) with the index ix_l USING gin (label gin_trgm_ops) qualified by pg_trgm's schema
When main(["import", "warehouse", "--project-dir", dir, "--schema", s, "--out", "models"]) runs
Then it returns 0, the written t model's index ix_l has postgres method gin and one opclass ending "gin_trgm_ops", and stderr has a line starting "note: extension pg_trgm is installed in schema"
```
