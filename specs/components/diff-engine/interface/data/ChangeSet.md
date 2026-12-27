# `ChangeSet` and `Change`

Dataclasses, fields in this order:

```json
{"changes": [{"kind": "alter_column_type", "unique_id": "entity.shop.orders",
              "relation_key": "core.orders", "classification": "safe",
              "column": "amount", "constraint": null, "constraint_kind": null,
              "detail": {"from_type": "DECIMAL(10,2)", "to_type": "DECIMAL(12,2)",
                         "change": "widening"},
              "message": "widen core.orders.amount from DECIMAL(10,2) to DECIMAL(12,2)"}],
 "unmanaged": ["core.legacy_table"],
 "warnings": []}
```

`unique_id` and `relation_key` are the entity's (the desired relation
key, after a rename), except for `drop_table`. `column` is the column's
name for a column change, else `null`. `constraint` is the name of the
constraint or index a change is about (the desired name, or the
catalog's for a drop or a validation), else `null`, and
`constraint_kind` its kind: `primary_key`, `unique`, `foreign_key`,
`check` or `index`. An entity with no catalog table gets `create_table`
and its grants only; its columns, keys and indexes are part of that
table. `changes` are sorted as R-DIFF-012 says.

`unmanaged` lists, sorted, the relation keys of the catalog tables that
nothing in the model matches and dmt did not deploy, and, as `<kind>
<name> on <relation key>`, what a plan leaves alone on a table it does
manage because no model can hold it (R-DIFF-020, D21), such as `column
price_with_tax on shop.product`.

| `kind` | Class | `detail` |
| --- | --- | --- |
| `create_table` | additive | `{}` |
| `drop_table` | destructive | `{}` (`unique_id` is the catalog table's) |
| `rename_table` | safe | `{"from": <old name>, "to": <new name>}` |
| `rebuild_table` | destructive | `{"reason": <text>}` |
| `add_column` | additive | `{"requires_empty_table": bool}` |
| `drop_column` | destructive | `{}` |
| `rename_column` | safe | `{"from", "to"}` |
| `alter_column_type` | safe when widening, else destructive | `{"from_type", "to_type", "change"}` |
| `alter_column_nullable` | safe | `{"nullable": bool}` |
| `alter_column_default` | safe | `{"from", "to"}`, plus `"sql": true` when the desired default is raw SQL (R-DIFF-021) |
| `alter_table_comment`, `alter_column_comment` | safe | `{"from", "to"}`, the catalog and desired descriptions, a missing one as `""` |
| `drop_constraint` | safe | `{"name": <catalog name>}`, plus `"expression"` (the catalog expression) for a check |
| `add_constraint` | additive | `{"mode": <mode>}`, plus `"expression"` (the desired expression) for a check, plus `"widens"` (the catalog name of the dropped check it widens, only when R-DIFF-015 says so) |
| `validate_constraint` | safe | `{"name": <catalog name>}` |
| `add_index` / `drop_index` | safe | `{}` / `{"name"}` |
| `grant` / `revoke` | safe | `{"privilege", "role"}` |
