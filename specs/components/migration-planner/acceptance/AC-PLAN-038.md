# AC-PLAN-038

Covers: R-PLAN-021
Kind: generated-test

```gherkin
Given Pg, a `dialect-core` BaseDialect subclass named "postgres" with capabilities.indexes true, create_extension(name, schema) returning ["CREATE EXTENSION IF NOT EXISTS " + name + (" SCHEMA " + schema if schema else "")] and fold_identifier(name) returning name.lower(), a manifest with new entities public.a, Sales.b and fresh.c, and declared extensions [{"name": "pg_trgm", "schema": "ext"}, {"name": "citext", "schema": "newext"}], none installed
When plan is called with a catalog whose platform is {"postgres": {"extensions": [], "opclasses": [], "schemas": ["public", "sales", "ext"]}}
Then the plan has create_schema steps for fresh only, the pg_trgm step's SQL is exactly ["CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"], and the citext step's SQL is dialect.create_schema("newext") followed by its CREATE EXTENSION
And with a catalog whose platform is None, there are create_schema steps for public, Sales and fresh, and the pg_trgm step's SQL starts with dialect.create_schema("ext"); and with the duckdb-named BaseDialect and the first catalog, there are create_schema steps for all three schemas
```
