# AC-BQ-007

Covers: R-BQ-006
Kind: generated-test

```gherkin
Given recorded rows: tables [core/orders/"\"Orders\""], columns [core/orders/id 1 "INT64" NO, core/orders/amount 2 "NUMERIC(10, 2)" YES, core/orders/tags 3 "ARRAY<STRUCT<a INT64>>" YES], key_constraints [core/orders/orders.pk$ PRIMARY KEY id 1]
When build_catalog is called
Then node table.core.orders has description "Orders", column types bigint, decimal(10,2) and array<struct<a:bigint>>, and primary key orders.pk$ [id]
```
