# `Node`

An entity, a source table, or (in a catalog) an introspected table.

```json
{"unique_id": "entity.shop.orders", "resource_type": "entity", "package": "shop",
 "name": "orders", "database": null, "schema": "core", "source_name": null,
 "description": "", "subject_area": null, "tags": [], "owner": null, "meta": {},
 "columns": [], "primary_key": null, "unique_keys": [], "foreign_keys": [],
 "checks": [], "indexes": [], "physical": {}, "grants": [], "renamed_from": null,
 "original_file_path": "models/orders.yml"}
```

`resource_type` is `entity`, `source` or `table` (catalog). `columns` is
a list of `Column` in declared order; `primary_key` a `KeyConstraint` or
`null`; `unique_keys` a list of `KeyConstraint`; `foreign_keys` of
`ForeignKey`; `checks` of `Check`; `indexes` of `Index`; `grants` of
`Grant`. `source_name` is set only for `source` nodes.
`original_file_path` is project-relative, or `null` in a catalog.
