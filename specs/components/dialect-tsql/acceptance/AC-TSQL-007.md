# AC-TSQL-007

Covers: R-TSQL-006
Kind: generated-test

```gherkin
Given dialect() and recorded rows: tables [core/orders/"Orders"], columns [core/orders/id 1 "BIGINT" NO null null YES; core/orders/note 2 "NVARCHAR(20)" YES "(N'x')" null NO], key_constraints [core/orders/pk_orders PRIMARY KEY id 1], indexes [core/orders/ix_orders_note false note 1]
When introspection_queries(["core"]) is called and build_catalog on the rows
Then the queries reference sys.key_constraints, sys.foreign_key_columns, sys.extended_properties and MS_Description; the node table.core.orders has id bigint identity True, note string(20) with default "'x'", primary key pk_orders, index ix_orders_note and description "Orders"
```
