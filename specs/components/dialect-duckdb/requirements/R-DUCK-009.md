# R-DUCK-009

**R-DUCK-009** — For tables created in a fresh schema of an in-memory DuckDB from `create_table` (modes from `dialect-core` `resolve_enforcement` with these capabilities) and `create_index`, `build_catalog` of the introspected rows MUST reproduce column names, logical types (with string lengths dropped), nullability, identity, defaults, descriptions, primary key and unique key columns, check expressions and index names.
