# AC-PG-017

Covers: R-PG-013
Kind: generated-test

```gherkin
Given DMT_TEST_POSTGRES_DSN (skipped when unset), a database of the test's own on that server (a fresh name; created by the test, connected to with the same DSN but that database, and dropped at the end even when the test fails; the test is skipped when the role can't create databases), in it a fresh schema s, a fresh schema x, an empty fresh schema e, and pg_trgm created with "CREATE EXTENSION pg_trgm SCHEMA x"
And table s.t (id bigint, label text) created from create_table, then create_index of index ix_l on [label] with postgres {"method": "gin", "opclass": ["x.gin_trgm_ops"]} and of ix_i on [id] without postgres
When introspection_queries([s]) runs and build_catalog reads the rows
Then the create_index SQL is "CREATE INDEX ix_l ON s.t USING gin (label x.gin_trgm_ops)" (with s the fresh schema's name), the catalog's ix_l has postgres {"method": "gin", "opclass": ["x.gin_trgm_ops"]}, ix_i has postgres None, the platform's extensions include {"name": "pg_trgm", "schema": x} its opclasses include {"name": "gin_trgm_ops", "schema": x, "method": "gin", "is_visible": false}, and its schemas include s, x, e and public
And create_extension("pg_trgm", "ext") is ["CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"]
```
