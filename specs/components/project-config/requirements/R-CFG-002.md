# R-CFG-002

**R-CFG-002** — `load_project` MUST raise `ConfigError` (path = the file) when: the YAML does not parse (message includes the parser problem and line); the top level is not a mapping; `name` is missing or not a name per `model-file-format.md`; `config-version` is missing or not `1`; any top-level key is not one listed in `interface/data/ProjectFile.md`; `defaults.enforcement` is not one of `auto`, `native`, `informational`, `test`; `defaults.constraint_validation` is not one of `immediate`, `deferred`.
