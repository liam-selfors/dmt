# R-XTASK-002

**R-XTASK-002** — `dmt export fastapi` MUST compile with `compile-task` (returning 1 on failure, with its diagnostics), call `fastapi-exporter` `export` with the target's `dialect-registry` dialect, made with the project's `quoting.identifier` and bound to the manifest, write every file as UTF-8 under `--out`, creating the directory, print each written path, and return 0. A file whose text would not change MUST NOT be written or printed; when none changes it prints `the API package is up to date`. An `ExportError` prints `error: <text>` to stderr, writes nothing and returns 3.
