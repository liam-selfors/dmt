# R-DUCK-006

**R-DUCK-006** — `introspection_queries(schemas)` MUST return the six queries of `dialect-core`'s `CatalogRows.md` written over `duckdb_tables()`, `duckdb_columns()`, `duckdb_constraints()` and `duckdb_indexes()` (or `information_schema` where it has the same data), with constraint names as DuckDB reports them, `constraint_id` the `constraint_index` of `duckdb_constraints()` in `key_constraints` and `foreign_keys`, `NOT NULL` entries of `duckdb_constraints()` excluded, and `checks.check_clause` taken from the constraint expression without its outer parentheses.
