# AC-DBTX-003

Covers: R-DBTX-003
Kind: generated-test

```gherkin
Given entity core.customer (id bigint pk, email string(320) not null, check "length(email) > 3" on email)
When export is called with contracts True
Then "models/core/_contracts.yml" has model stg_customer with contract enforced true and email constraints [{"type": "not_null", "warn_unsupported": false}, {"type": "check", "expression": "length(email) > 3", "warn_unsupported": false}], id constraints including {"type": "primary_key", "warn_unsupported": false}, and "models/core/stg_customer.sql" is "select\n    id,\n    email\nfrom {{ source('core', 'customer') }}\n"
```
