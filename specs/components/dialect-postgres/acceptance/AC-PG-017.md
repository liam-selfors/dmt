# AC-PG-017

Covers: R-PG-013
Kind: generated-test

```gherkin
Given DMT_TEST_POSTGRES_DSN (skipped when unset), a fresh schema s and a fresh schema x, pg_trgm created with "CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA x" when it isn't installed (the test is skipped when pg_trgm is installed already in another schema, and drops it at the end only if it created it)
And table s.t (id bigint, label text) created from create_table, then create_index of index ix_l on [label] with postgres {"method": "gin", "opclass": ["x.gin_trgm_ops"]} and of ix_i on [id] without postgres
When introspection_queries([s]) runs and build_catalog reads the rows
Then the create_index SQL is "CREATE INDEX ix_l ON s.t USING gin (label x.gin_trgm_ops)" (with s the fresh schema's name), the catalog's ix_l has postgres {"method": "gin", "opclass": ["x.gin_trgm_ops"]}, ix_i has postgres None, the platform's extensions include {"name": "pg_trgm", "schema": x} and its opclasses include {"name": "gin_trgm_ops", "schema": x, "method": "gin", "is_visible": false}
And create_extension("pg_trgm", "ext") is ["CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"]
```
