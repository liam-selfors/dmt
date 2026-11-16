# AC-COMP-008

Covers: R-COMP-008
Kind: generated-test

```gherkin
Given entity orders with column code unique true, unique_keys [{columns: [a, b]}], indexes [{columns: [c]}] and checks [{expression: "a > 0"}, {name: ck_named, expression: "b > 0"}, {expression: "c > 0"}]
When compile_documents runs
Then unique keys are uq_orders_a_b then uq_orders_code, the index is ix_orders_c, and checks are ck_orders_1, ck_named, ck_orders_2
```
