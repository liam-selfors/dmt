# AC-ORA-006

Covers: R-ORA-005
Kind: generated-test

```gherkin
Given dialect() and recorded rows: tables [CORE/ORDERS/"Orders"], columns [CORE/ORDERS/ID 1 "NUMBER(19)" NO null null YES; CORE/ORDERS/NOTE 2 "VARCHAR2(20 CHAR)" YES "'x' \n" "a note" NO], key_constraints [CORE/ORDERS/PK_ORDERS PRIMARY KEY ID 1], checks [CORE/ORDERS/CK_ORDERS_1 "amount >= 0"]
When introspection_queries(["core"]) is called and build_catalog on the rows
Then the queries reference ALL_TAB_COLUMNS, ALL_CONS_COLUMNS and search_condition_vc, and each of the six queries matches, case-insensitively, the regular expression `UPPER\(\s*(\w+\.)?(owner|table_owner)\s*\)\s+IN\s+\('CORE'\)` (an owner filter, column aliases allowed); the node table.core.orders has ID bigint identity True, NOTE string(20) with default "'x'" described "a note", primary key PK_ORDERS and check CK_ORDERS_1
```
