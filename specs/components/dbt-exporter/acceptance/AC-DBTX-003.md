# AC-DBTX-003

Covers: R-DBTX-003
Kind: generated-test

```gherkin
Given entity core.customer (id bigint pk, email string(320) not null, check "length(email) > 3" on email)
When export is called with contracts True
Then "models/core/_contracts.yml" has model stg_customer with contract enforced true and email constraints [{"type": "not_null"}, {"type": "check", "expression": "length(email) > 3"}], and "models/core/stg_customer.sql" is "select\n    id,\n    email\nfrom {{ source('core', 'customer') }}\n"
```
