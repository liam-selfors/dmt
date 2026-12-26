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
| `alter_column_default` | safe | `{"from", "to"}` |
| `alter_table_comment`, `alter_column_comment` | safe | `{"from", "to"}` |
| `drop_constraint` | safe | `{"name": <catalog name>}`, plus `"expression"` (the catalog expression) for a check |
| `add_constraint` | additive | `{"mode": <mode>}`, plus `"expression"` (the desired expression) for a check, plus `"widens"` (the catalog name of the dropped check it widens, only when R-DIFF-015 says so) |
| `validate_constraint` | safe | `{"name": <catalog name>}` |
| `add_index` / `drop_index` | safe | `{}` / `{"name"}` |
| `grant` / `revoke` | safe | `{"privilege", "role"}` |
