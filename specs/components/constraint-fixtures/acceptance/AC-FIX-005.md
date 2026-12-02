# AC-FIX-005

Covers: R-FIX-003
Kind: generated-test

`M` and the project directory are AC-FIX-002's.

```gherkin
Given that project directory
When load_fixtures(dir, ["fixtures"], M) is called
Then the FixtureError messages include "fixtures/b.yml: f4: ambiguous entity customer: entity.crm_pkg.customer, entity.shop.customer", "fixtures/b.yml: f5: unknown entity nowhere", "fixtures/b.yml: f5: unknown column colour of orders" and "fixtures/b.yml: f5: value of amount must be a scalar or null"

Given a project directory whose only file fixtures/ok.yml holds version 1 and fixtures [{name: k1, insert: {CORE.ORDERS: [{AMOUNT: 2, Id: 7}]}, expect: accepted}]
When load_fixtures(dir, ["fixtures"], AC-FIX-001's manifest) is called
Then k1's inserts are [{"unique_id": "entity.shop.orders", "rows": [{"amount": 2, "id": 7}]}]
```
