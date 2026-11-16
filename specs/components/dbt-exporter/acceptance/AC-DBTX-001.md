# AC-DBTX-001

Covers: R-DBTX-001
Kind: generated-test

```gherkin
Given a manifest with entities core.customer (id bigint pk, email string(320) unique not null classified pii, description "Customers", tags ["crm"]) and core.orders (id bigint pk, customer_id bigint not null references customer, status string with accepted_values ["new","paid"]) and the dialect-core BaseDialect
When export is called
Then "sources/core.yml" loads to a source named core whose customer table has description "Customers", tags ["crm"], meta.dmt.unique_id "entity.shop.customer", id data_type BIGINT with data_tests ["not_null", "unique"] and email meta.dmt.classification "pii"
```
