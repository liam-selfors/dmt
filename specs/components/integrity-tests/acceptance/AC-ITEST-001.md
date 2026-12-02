# AC-ITEST-001

Covers: R-ITEST-001
Kind: generated-test

```gherkin
Given entity orders with modes {"pk_orders": "native", "fk_orders_customer": "test", "ck_orders_1": "informational"} and non-nullable column id
When build_tests is called with the dialect-core BaseDialect, then with include_native True
Then the first returns tests for fk_orders_customer and ck_orders_1 only; the second also has pk_orders and not_null__orders__id, whose constraint is "id" and mode "native"
```
