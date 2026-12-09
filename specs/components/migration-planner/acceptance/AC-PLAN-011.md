# AC-PLAN-011

Covers: R-PLAN-010, R-PLAN-003
Kind: generated-test

`Dx` is a subclass of `dialect-core`'s `BaseDialect` whose capabilities equal the base's except `index_blocks_alter` true. The catalog has `core.orders` (columns `id`, `note`, `legacy`; indexes `ix_note` [`note`] and `ix_old` [`legacy`]) and `core.items` (columns `id`, `sku`; index `ix_sku` [`sku`]). The manifest's `orders` renames `note` to `memo` (`renamed_from: note`), drops `legacy`, and has indexes `ix_note` [`memo`] and `ix_new` [`id`]; its `items` adds a column `qty integer` and keeps `ix_sku`, with no other change.

```gherkin
Given Dx and BaseDialect
When plan is called with each and allow_destructive true
Then with Dx the orders steps are, in order: drop_index ix_note and drop_index ix_old (drop_constraint phase), rename_column note to memo, create_index ix_note on [memo] and create_index ix_new (index phase), drop column legacy; there is no other orders index step, and items has only its add_column step
And with BaseDialect the index steps for orders come from the diff: drop_index ix_note in the drop_constraint phase (it is replaced, R-PLAN-003), create_index ix_note on [memo] and create_index ix_new in the index phase, then drop_index ix_old in the drop phase; no drop_index of ix_old happens before the rename
```
