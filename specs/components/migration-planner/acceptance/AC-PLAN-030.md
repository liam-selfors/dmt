# AC-PLAN-030

Covers: R-PLAN-017
Kind: generated-test

`Lake` is a `BaseDialect` subclass whose `alter_column_nullable` raises `UnsupportedOperation`; `Dx` is one whose capabilities equal the base's except `index_blocks_alter` true. The catalog holds `core.parent` (column `id` integer, primary key `pk_parent`) and `core.old_t` (columns `id` integer and `parent_id` integer, both nullable; foreign key `fk_old` [`parent_id`] to `core.parent` [`id`]; index `ix_t` on [`id`]). A step is compared as the tuple (phase, kind, classification, unique_id, relation_key, description).

```gherkin
Given Lake, and a manifest with parent unchanged and entity shop.t (schema core, renamed_from old_t, the same columns, foreign key and index, but id not nullable)
When plan is called
Then the first step is ("drop_constraint", "drop_constraint", "safe", "entity.shop.t", "core.old_t", "drop foreign_key fk_old on core.old_t") with reasons [], every other step has kind rebuild_table and relation_key "core.t", and warnings holds exactly "rebuilding core.t: alter_column_nullable not supported on ansi"
Given Dx and that manifest
When plan is called
Then the steps include ("drop_constraint", "drop_index", "safe", "entity.shop.t", "core.old_t", "drop index ix_t on core.old_t") and ("index", "add_index", "safe", "entity.shop.t", "core.t", "create index ix_t on core.t"), both with reasons []
```
