# AC-PLAN-036

Covers: R-PLAN-019
Kind: generated-test

```gherkin
Given Pg, a `dialect-core` BaseDialect subclass named "postgres" with capabilities.indexes true and create_extension(name, schema) returning ["CREATE EXTENSION IF NOT EXISTS " + name + (" SCHEMA " + schema if schema else "")], a manifest with platform {"postgres": {"extensions": [{"name": "pg_trgm", "schema": "ext"}, {"name": "citext", "schema": null}, {"name": "btree_gin", "schema": "a"}]}} and one new entity core.t
And a catalog whose platform lists the extensions citext (schema public) and btree_gin (schema public)
When plan is called, and again with select [the entity's unique id]
Then the first step is create_extension "create extension pg_trgm in schema ext" with SQL statements dialect.create_schema("ext") followed by "CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext", before the create_schema step, no step creates citext or btree_gin, and the warnings include "extension btree_gin is installed in schema public, not a; dmt doesn't move it"; with select, the same step comes first and its description ends "(declared in dmt_project.yml, so created whatever --select selects)"
And with the duckdb-named BaseDialect and an index ix_l with postgres {"method": "gin", "opclass": [null]}, the plan has no create_extension step, its create_index SQL has no USING, and the warnings include "extensions in dmt_project.yml are used only on PostgreSQL" and "index ix_l of core.t: its postgres options are not used on duckdb"
```
