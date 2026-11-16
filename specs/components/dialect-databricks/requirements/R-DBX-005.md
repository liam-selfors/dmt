# R-DBX-005

**R-DBX-005** — `introspection_queries(schemas, database)` MUST return the six `CatalogRows.md` queries over `<database>.information_schema` (`tables` with `comment`, `columns` with `full_data_type` as `data_type` and `comment`, `table_constraints` + `key_column_usage` for primary keys, `referential_constraints` + `key_column_usage` + `constraint_column_usage` for foreign keys, `check_constraints` for checks); `indexes` returns no rows. `database` is required: `None` raises `ValueError`.
