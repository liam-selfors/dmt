# AC-PLAN-013

Covers: R-PLAN-006
Kind: generated-test

The dialect is `dialect-core`'s `BaseDialect`. The catalog has `core.y` and `core.z` (each column `id integer`) and `core.orders` (column `id integer`, foreign key `fk_old` [`id`] to `core.y` [`id`]); the manifest has entities `shop.y` and `shop.z` (schema `core`), each also gaining a column `note string`, and `shop.orders` (schema `core`, column `id integer`, no foreign keys).

```gherkin
Given that catalog and manifest
When plan is called with select ["entity.shop.y"]
Then the only step is the add_column of note on core.y, warnings has no "drop_table changes are skipped when selecting", and enforcement has exactly the key entity.shop.y
```

```gherkin
Given that catalog and manifest
When plan is called with select ["entity.shop.orders"]
Then the only step is a drop_constraint step whose description contains "fk_old" and whose SQL is "ALTER TABLE core.orders DROP CONSTRAINT fk_old"
```
