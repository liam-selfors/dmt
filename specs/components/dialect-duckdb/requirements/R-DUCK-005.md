# R-DUCK-005

**R-DUCK-005** — For a column with `identity: true`, `create_table` MUST emit `CREATE SEQUENCE IF NOT EXISTS <schema>.<table>_<column>_seq` (each part through `quote_identifier`) before the `CREATE TABLE`, render the column with `DEFAULT nextval('<schema>.<table>_<column>_seq')` and no identity clause, and `drop_table` MUST append `DROP SEQUENCE IF EXISTS` for each identity column's sequence. `build_catalog` MUST report a column whose default starts with `nextval(` as `identity` true with `default` `None`.
