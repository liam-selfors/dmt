# R-SCH-002

**R-SCH-002** — `validate` MUST report one `SchemaIssue` per schema violation found by validating `data` against `json_schema()`, including every violation (not only the first), with `pointer` as specified in `interface/data/SchemaIssue.md` and a human-readable `message`. `data` = `None` MUST yield exactly one issue at pointer `""` with message `file is empty`.
