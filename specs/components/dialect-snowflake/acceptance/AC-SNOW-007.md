# AC-SNOW-007

Covers: R-SNOW-006
Kind: generated-test

```gherkin
Given recorded rows: tables [CORE/ORDERS/"Orders"], columns [CORE/ORDERS/ID ordinal 1 "NUMBER(38,0)" NO null null YES, CORE/ORDERS/CUSTOMER_ID 2 "NUMBER(38,0)" YES null null NO], key_constraints [CORE/ORDERS/PK_ORDERS PRIMARY KEY ID 1], foreign_keys [CORE/ORDERS/FK_ORDERS_CUSTOMER CUSTOMER_ID 1 -> CORE/CUSTOMER/ID, on_delete "NO ACTION"]
When build_catalog is called
Then node table.core.orders has column ID (type bigint, nullable False, identity True) and CUSTOMER_ID, description "Orders", primary key PK_ORDERS [ID], and foreign key FK_ORDERS_CUSTOMER to table.core.customer with on_delete no_action
```
