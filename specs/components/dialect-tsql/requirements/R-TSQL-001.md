# R-TSQL-001

**R-TSQL-001** — `dialect(variant)` MUST return a `TSQLDialect` with `name` `"tsql"` and `variant` the given variant (`sqlserver` for `None`), with the capabilities of that variant's column of `interface/data/TSQLMapping.md`; any other variant MUST raise `ValueError` listing the three.
