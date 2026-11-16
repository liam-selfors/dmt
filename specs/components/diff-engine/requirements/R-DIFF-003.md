# R-DIFF-003

**R-DIFF-003** — Columns MUST be matched case-insensitively by name; a desired column absent from the catalog node whose `renamed_from` matches a catalog column MUST produce `rename_column` and be compared with it. Desired columns still unmatched MUST produce `add_column` with `requires_empty_table` true when the column is not nullable and has no default; catalog columns still unmatched MUST produce `drop_column`.
