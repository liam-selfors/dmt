# R-DCORE-020

**R-DCORE-020** — `build_catalog` MUST set `meta.unmodelled` exactly as `interface/data/Unmodelled.md` states, on every dialect, reading logical and physical types with the dialect's own `logical_type` and `render_type`. It MUST NOT raise for any table, column, constraint or index that the rows describe, however named or typed (D21).
