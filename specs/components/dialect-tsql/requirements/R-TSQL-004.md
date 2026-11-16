# R-TSQL-004

**R-TSQL-004** — For the fabric variant, `create_table` MUST render no constraint items inside `CREATE TABLE` and instead follow it with one `add_constraint` statement per declared (non-`test`) constraint, in the item order of `dialect-core`'s `create_table` (primary key, unique keys, foreign keys).
