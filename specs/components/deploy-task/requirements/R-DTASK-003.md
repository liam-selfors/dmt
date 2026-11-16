# R-DTASK-003

**R-DTASK-003** — Selection: when `--select` or `--exclude` is given, the selected entity ids MUST come from `selector-engine` `select(manifest, select, exclude, previous=<--state manifest>)`, passed to `migration-planner` and `integrity-tests` as `select`; otherwise `None`.
