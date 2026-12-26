# Constraints (UniqueKey, ForeignKey, Check, Index)

**UniqueKey**: `name` (default `uq_<entity>_<col1>[_<colN>]`), `columns`
(non-empty list of column names).

**ForeignKey**:

| Key | Default | Meaning |
| --- | --- | --- |
| `name` | `fk_<entity>_<referenced node name>[_<n>]` | `_<n>` (2, 3, …) is appended only when the entity has more than one foreign key to the same node, in declaration order. |
| `columns` | required | Child columns. |
| `references` | required | A ref expression. |
| `referenced_columns` | the referenced node's primary key columns | MUST be the referenced node's primary key or one of its unique keys, in the same order, and the same count as `columns`. |
| `on_delete` | `no_action` | One of `no_action`, `restrict`, `cascade`, `set_null`, `set_default`. |
| `on_update` | `no_action` | Same values. |
| `cardinality` | `many_to_one`, or `one_to_one` when `columns` exactly equals a primary or unique key of the child | One of `many_to_one`, `one_to_one`. Used by the ERD and dbt export. |
| `optional` | `true` if any child column is nullable | Whether a child row may have no parent. |
| `enforcement` | `auto` | One of `auto`, `native`, `informational`, `test`. |

**Check**: `name` (default `ck_<entity>_<n>`, `n` from 1 in declaration
order), `expression` (a SQL boolean expression over the entity's own
columns, written in the portable subset: comparison, `and`/`or`/`not`,
`in (...)`, `between`, `is [not] null`, `like`, arithmetic, literals),
`enforcement` (as above).

**Index**: `name` (default `ix_<entity>_<col1>[_<colN>]`), `columns`,
`unique` (default `false`), and `postgres` (optional, used only on
PostgreSQL, D18): a mapping with `method` (an index access method such as
`gin`, default `btree`) and `opclass` (a list with one operator class name
or `null` per column, `null` meaning the column type's default). Rendered only on dialects whose capability
matrix supports secondary indexes; ignored elsewhere with an info-level
compile message.

Primary keys and unique keys also accept `enforcement` when written in
the long form `primary_key: {columns: [...], enforcement: ...}`.
