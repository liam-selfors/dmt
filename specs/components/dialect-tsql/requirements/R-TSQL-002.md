# R-TSQL-002

**R-TSQL-002** — `render_type` and `logical_type` MUST follow the variant's column of `interface/data/TSQLMapping.md`. For synapse, `string(n)` with n > 4000 MUST raise `UnsupportedOperation`.
