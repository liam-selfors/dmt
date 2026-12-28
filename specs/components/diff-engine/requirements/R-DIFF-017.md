# R-DIFF-017

**R-DIFF-017** — Wherever `diff` matches desired columns, checks, keys, foreign keys or indexes to catalog ones case-insensitively (R-DIFF-003, R-DIFF-009, R-DIFF-016), a catalog name spelled exactly like the desired name MUST win over another that differs only in case, and the catalog object it doesn't match MUST be treated as any unmatched catalog object, which gets its `drop_constraint` or `drop_index` (liam-selfors/dmt#81).
