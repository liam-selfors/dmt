# R-ITASK-004

**R-ITASK-004** — `dmt dbt export` MUST compile with `compile-task` (returning 1 on failure), call `dbt-exporter` `export(manifest, dialect, contracts=--contracts, dbt_utils=not --no-dbt-utils)`, write every file under `--out` (taken as given, so a relative one is relative to the current directory, not the project directory), refusing (return 1, nothing written) when any exists and `--overwrite` is absent, and print each path as `os.path.join(<--out as given>, <the file's relative path>)`, one per line.
