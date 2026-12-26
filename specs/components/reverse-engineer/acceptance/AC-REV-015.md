# AC-REV-015

Covers: R-REV-013
Kind: generated-test

```gherkin
Given a catalog with table shop.item whose columns are id (integer), ip ("INET"), twice (integer) and code (string, default "'a\b' || 'c'", default_printed "('a\b'::text || 'c'::text)", with one backslash each), primary key pk_i [id], unique key uq_ip [ip], foreign key fk_far [id] -> table.auth.users [id], checks ck_ip "(ip IS NOT NULL)", ck_ok "(id > 0)" and ck_bad "(gone > 0)", index ix_id [id], and meta.unmodelled [{"kind": "column", "name": "ip", "reason": "type inet can't be modelled yet"}, {"kind": "column", "name": "twice", "reason": "a generated column can't be modelled yet"}, {"kind": "default", "name": "code", "reason": "its SQL has a string with a backslash or a line break"}, {"kind": "unique", "name": "uq_ip", "reason": "it uses the column ip, which can't be modelled"}, {"kind": "foreign_key", "name": "fk_far", "reason": "far"}, {"kind": "check", "name": "ck_ip", "reason": "it uses the column ip, which can't be modelled"}, {"kind": "index", "name": "ux_item_note", "reason": "an expression or partial index can't be modelled yet"}]
And the table shop."Order Line" (column id) with meta.unmodelled [{"kind": "table", "name": "Order Line", "reason": "its name can't be used in a model"}], the table shop.dmt_audit, and platform {"views": [{"schema": "shop", "name": "open_items", "kind": "view"}, {"schema": "shop", "name": "totals", "kind": "materialized view"}, {"schema": "shop", "name": "far", "kind": "foreign table"}]}
When to_model_files(catalog, adapter_type="postgres") and skipped_objects(catalog, adapter_type="postgres") run
Then the only file is shop/item.yml, its entity has the columns id and code, code without a default, the primary key, the check ck_ok, the index ix_id, and no unique_keys or foreign_keys key
And the lines are exactly, in this order:
  "skipped column ip on shop.item: type inet can't be modelled yet"
  "skipped column twice on shop.item: a generated column can't be modelled yet"
  "skipped default of code on shop.item: its SQL has a string with a backslash or a line break"
  "skipped unique key uq_ip on shop.item: it uses the column ip, which can't be modelled"
  "skipped foreign key fk_far on shop.item: far"
  "skipped check ck_ip on shop.item: it uses the column ip, which can't be modelled"
  "skipped index ux_item_note on shop.item: an expression or partial index can't be modelled yet"
  "skipped check ck_bad on shop.item: it names gone, which isn't a column of the model"
  "skipped table shop.Order Line: its name can't be used in a model"
  "skipped view shop.open_items: dmt doesn't model views"
  "skipped materialized view shop.totals: dmt doesn't model views"
  "skipped foreign table shop.far: dmt doesn't model foreign tables"
And without adapter_type, ck_bad is written and has no line
And for a catalog with nothing listed, no views and only checks that compile, skipped_objects returns []
```
