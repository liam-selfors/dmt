# AC-ITASK-011

Covers: R-ITASK-006
Kind: generated-test

```gherkin
Given the environment variable COLUMNS set to "200" (monkeypatch), so argparse wraps no help line
When main runs ["import", "--help"], ["dbt", "--help"], ["import", "warehouse", "--help"], ["import", "ddl", "--help"], ["dbt", "export", "--help"], ["dbt", "lineage", "--help"] and ["dbt", "export", "-h"]
Then each returns 0 (never 3), and the stdout of each subcommand, with every run of whitespace made one space, contains the Help text of `--project-dir` and of each argument the Help table names for that subcommand; and the stdout of ["import", "--help"] and of ["dbt", "--help"], made one-spaced the same way, contains the Subcommands text of each of its subcommands
```
