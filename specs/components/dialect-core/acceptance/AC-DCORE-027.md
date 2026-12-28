# AC-DCORE-027

Covers: R-DCORE-019
Kind: generated-test

```gherkin
Given rows for table shop.orders with the columns id (integer, not nullable, is_identity YES, column_default "nextval('shop.orders_id_seq'::regclass)"), status ("shop.order_status", column_default "'new'::text", enum_labels ["new", "it's paid", "Shipped"]) and total ("integer", column_default "(id * 2)", generated " (id * 2) "), and views rows [{table_schema: shop, table_name: open_orders, kind: view}, {table_schema: shop, table_name: totals, kind: "materialized view"}]
When BaseDialect().build_catalog(rows) runs
Then id has identity True, default None and default_printed "nextval('shop.orders_id_seq'::regclass)"
And status has type "string", accepted_values ["new", "it's paid", "Shipped"], meta.enum_type "shop.order_status" and default "'new'"
And total has default None, default_printed None, identity False and meta.generated "(id * 2)"
And the catalog's platform is {"views": [{"schema": "shop", "name": "open_orders", "kind": "view"}, {"schema": "shop", "name": "totals", "kind": "materialized view"}]}
When the views rows are left out, and when they are []
Then the platform is None
When the rows have both those views rows and the schemas rows [{schema_name: shop}]
Then the platform is {"postgres": {"extensions": [], "opclasses": [], "schemas": ["shop"]}, "views": <the same two entries>}
```
