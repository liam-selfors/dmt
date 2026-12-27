# AC-PG-020

Covers: R-PG-014
Kind: generated-test

```gherkin
Given a live server at VAR-DMT-TEST-POSTGRES-DSN (skipped when unset) and a fresh schema s holding table s.t (id integer PRIMARY KEY, note text, span int4range, twice integer GENERATED ALWAYS AS (id * 2) STORED, CONSTRAINT ck_note CHECK (note <> ''), CONSTRAINT ck_twice CHECK (twice > id), CONSTRAINT ex_span EXCLUDE USING gist (span WITH &&)), the indexes ix_plain on (note), ix_expr on (id, lower(note)), ix_part on (id) WHERE note IS NOT NULL and ux_both UNIQUE on (lower(note)) WHERE note IS NOT NULL, the view s.v, the materialized view s.m, each selecting from s.t, and another fresh schema holding a view
When introspection_queries([s]) runs and build_catalog reads the rows
Then the indexes rows of ix_expr are two, the first with column_name "id" and the second with column_name null
And table s.t's indexes are exactly [ix_plain] and its checks are ck_note and ck_twice
And its meta.unmodelled has, for kind check, only ck_twice ("it uses the column twice, which can't be modelled"), and for kind index exactly ex_span ("an exclusion constraint can't be modelled yet"), ix_expr, ix_part and ux_both (each "an expression or partial index can't be modelled yet")
And the catalog's platform["views"], a top-level key beside platform["postgres"] (dialect-core CatalogRows), is [{"schema": s, "name": "m", "kind": "materialized view"}, {"schema": s, "name": "v", "kind": "view"}] (with s the fresh schema's name)
```
