# R-COMP-011

**R-COMP-011** — Unset `referenced_columns` MUST default to the referenced node's primary key columns. `referenced_columns` MUST equal (as an ordered, case-insensitive list) the referenced node's primary key or one of its unique keys, else `E208`; the counts of `columns` and `referenced_columns` MUST match, else `E209`. When the referenced node is a source table with no declared columns, only `E209` applies and `referenced_columns` MUST be given explicitly, else `E208`.
