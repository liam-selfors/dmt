# AC-PLAN-043

Covers: R-PLAN-021
Kind: generated-test

```gherkin
Given Pg (testing.md) and a manifest with new entities Sales.b and "My Sales".c, and declared extensions [{"name": "pg_trgm", "schema": "Ext"}, {"name": "citext", "schema": "Ext"}, {"name": "hstore", "schema": "EXT"}]
When plan is called with a catalog that has no tables and whose platform is {"postgres": {"extensions": [{"name": "citext", "schema": "Ext"}, {"name": "hstore", "schema": "ext"}], "opclasses": [], "schemas": ["public", "Sales", "My Sales", "Ext"]}}
Then the plan has exactly one create_schema step, for Sales, whose SQL is dialect.create_schema("Sales"); the steps described "create extension pg_trgm in schema Ext" have, in order, the SQL of dialect.create_schema("Ext") followed by its CREATE EXTENSION (one statement per step); there is no step for citext or hstore; and the warnings include "extension citext is installed in schema Ext, not Ext; dmt doesn't move it" and no warning names hstore
And with the schemas ["public", "sales", "ext"] there is no create_schema step for Sales, one for "My Sales", and the steps described "create extension pg_trgm in schema Ext" are exactly one, its CREATE EXTENSION
```
