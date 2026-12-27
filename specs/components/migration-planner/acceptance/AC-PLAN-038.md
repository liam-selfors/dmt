# AC-PLAN-038

Covers: R-PLAN-021
Kind: generated-test

Pg is the dialect of testing.md. The manifest has the new entities public.a, Sales.b and fresh.c, and the declared extensions pg_trgm (schema ext) and citext (schema newext), none installed. The first catalog has no tables and the platform {"postgres": {"extensions": [], "opclasses": [], "schemas": ["public", "sales", "ext"]}}.

```gherkin
Given Pg and the first catalog
When plan is called
Then the create_schema steps are those for fresh only
And the steps described "create extension pg_trgm in schema ext" are exactly one, whose SQL is "CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"
And the steps described "create extension citext in schema newext" are two, whose SQL is dialect.create_schema("newext")[0] and then "CREATE EXTENSION IF NOT EXISTS citext SCHEMA newext"

Given Pg and the same catalog with platform None
When plan is called
Then there are create_schema steps for public, Sales and fresh
And the first step described "create extension pg_trgm in schema ext" has the SQL dialect.create_schema("ext")[0]

Given the duckdb-named BaseDialect and the first catalog
When plan is called
Then there are create_schema steps for all three schemas
```
