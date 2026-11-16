# AC-DBX-006

Covers: R-DBX-005
Kind: generated-test

```gherkin
Given dialect() and recorded rows: tables [core/orders/"Orders"], columns [core/orders/id 1 "bigint" NO null null YES], key_constraints [core/orders/pk_orders PRIMARY KEY id 1], checks [core/orders/ck_orders_1 "amount >= 0"]
When introspection_queries(["core"], database="main") is called and build_catalog on the rows
Then the queries reference main.information_schema.check_constraints and full_data_type; the node table.core.orders has id bigint identity True, primary key pk_orders, check ck_orders_1 "amount >= 0" and description "Orders"; database None raises ValueError
```
