# AC-DTASK-034

Covers: R-DTASK-019
Kind: generated-test

```gherkin
Given a postgres target (DMT_TEST_POSTGRES_DSN, a fresh schema; skipped when unset) and a project whose dmt_project.yml declares postgres: {extensions: [dmt_no_such_extension]} with one entity
When "dmt apply" runs
Then it exits 1, and its output contains "could not create extension dmt_no_such_extension: the role needs the right to create it"
```
