# R-DIFF-019

**R-DIFF-019** — A catalog column with `meta.enum_type` (an enum; its labels are the catalog column's `accepted_values`, dialect-core `CatalogRows.md`) MUST be compared with its desired column by labels instead of by R-DIFF-004:

- They **match** when the desired `type` is `string` and its `accepted_values` holds exactly the enum's labels, as strings, in any order. There is then no `alter_column_type`, and the desired column's own check, `dialect.accepted_value_checks`' `ck_<entity>_<column>_values`, MUST NOT produce an `add_constraint` when no catalog check matches it, because the type already refuses every other value. A catalog check that it does match is handled as any other.
- Otherwise there MUST be one `alter_column_type`, `destructive`, with `detail.change` `incompatible` and `from_type`/`to_type` as in R-DIFF-004 (also when the logical types are equal), its checks are compared as any other, and the change set's `warnings` MUST get `<relation key>.<column> has the enum type <meta.enum_type>; the plan keeps it only while the model has type string and accepted_values with exactly its labels (<labels joined by ", ">). To keep the enum, change its labels in the database or the list in the model`.

The labels are compared case-sensitively. Every other comparison of the column (nullability, default, comment) is unchanged (D21, liam-selfors/dmt#80).
