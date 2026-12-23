# R-DCORE-003

**R-DCORE-003** — `accepted_value_checks(node)` MUST return one `manifest-types` `Check` per column with non-null `accepted_values`, in column order, named `ck_<entity>_<column>_values`, with expression `<column> IN (<v1>, <v2>, ...)` where `<column>` is the name passed through `quote` (default: unchanged), strings are rendered with `literal` (default `sql_string`), numbers with `repr` for floats and `str` for ints, and booleans as `TRUE`/`FALSE`, and enforcement `auto`.
