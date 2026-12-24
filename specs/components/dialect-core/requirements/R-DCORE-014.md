# R-DCORE-014

**R-DCORE-014** — `build_catalog` MUST set each column's `default_printed` to its `column_default` row value with surrounding whitespace removed, never passed through `normalize_default`, and `None` when the value is null, alongside the normalized `default` (D16). Dialects whose `build_catalog` rewrites rows before calling the base (such as DuckDB's identity columns) keep this, since the base sets it.
