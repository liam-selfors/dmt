# AC-DCORE-008

Covers: R-DCORE-008
Kind: generated-test

```gherkin
Given rows {"tables": [{"table_schema": "core", "table_name": "orders", "comment": null}], "columns": [two rows for id (ordinal 1, "bigint", "NO", null, null, "YES") and note (ordinal 2, "varchar ( 20 )", "YES", "('x'::varchar)", "a note", "NO")], "key_constraints": [pk_orders PRIMARY KEY id 1], "foreign_keys": [fk_orders_c on id -> core.customer.id, on_delete "SET NULL", on_update null]}
When build_catalog is called on BaseDialect()
Then node table.core.orders has columns id (type bigint, nullable False, identity True) and note (type string(20), meta.physical_type "VARCHAR(20)", default "'x'", description "a note"),
  primary key pk_orders [id], and foreign key fk_orders_c with ref_unique_id table.core.customer, on_delete set_null and on_update no_action
```
