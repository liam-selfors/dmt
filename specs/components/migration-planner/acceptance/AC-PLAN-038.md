# AC-PLAN-038

Covers: R-PLAN-021
Kind: generated-test

```gherkin
Given Pg, a `dialect-core` BaseDialect subclass named "postgres" with capabilities.indexes true, create_extension(name, schema) returning ["CREATE EXTENSION IF NOT EXISTS " + name + (" SCHEMA " + schema if schema else "")] and fold_identifier(name) returning name.lower(), a manifest with new entities public.a, Sales.b and fresh.c, and declared extensions [{"name": "pg_trgm", "schema": "ext"}, {"name": "citext", "schema": "newext"}], none installed
When plan is called with a catalog whose platform is {"postgres": {"extensions": [], "opclasses": [], "schemas": ["public", "sales", "ext"]}}
Then the plan has create_schema steps for fresh only, the steps described "create extension pg_trgm in schema ext" have, in order, exactly the SQL ["CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"], and those described "create extension citext in schema newext" have, in order, the SQL of dialect.create_schema("newext") followed by its CREATE EXTENSION (each statement of a phase step is a plan step of its own, all with the same description)
And with a catalog whose platform is None, there are create_schema steps for public, Sales and fresh, and the first step described "create extension pg_trgm in schema ext" has the SQL of dialect.create_schema("ext"); and with the duckdb-named BaseDialect and the first catalog, there are create_schema steps for all three schemas
```
