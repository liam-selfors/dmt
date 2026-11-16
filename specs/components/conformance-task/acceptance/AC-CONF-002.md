# AC-CONF-002

Covers: R-CONF-002
Kind: generated-test

```gherkin
Given nothing
When reference_manifest("s1", "p", "t", "duckdb") is called
Then it has entities entity.dmt_conformance.cf_customer, cf_order and cf_note in schema s1, cf_order has foreign key fk_cf_order_cf_customer and check ck_cf_order_1 "amount >= 0"
```
