# AC-CONF-002

Covers: R-CONF-002
Kind: generated-test

```gherkin
Given nothing
When reference_manifest("s1", "p", "t", "duckdb") is called
Then it has entities entity.dmt_conformance.cf_customer, cf_order and cf_note in schema s1, cf_order has foreign key fk_cf_order_cf_customer and check ck_cf_order_1 "amount >= 0", and the columns are exactly cf_customer id bigint (not null, identity), email string(320) (not null), status string(10) (nullable, default "'new'"), created_at timestamp_tz (nullable); cf_order id bigint (not null), customer_id bigint (not null), amount decimal(12,2) (nullable); cf_note id integer (not null), body string (nullable)
```
