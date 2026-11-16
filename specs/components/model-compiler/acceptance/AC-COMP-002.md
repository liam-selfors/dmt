# AC-COMP-002

Covers: R-COMP-002
Kind: generated-test

```gherkin
Given a minimal project "shop" with entity "Customer" in models/a.yml and entity "customer" in models/b.yml, both in schema core
When compile_project runs
Then the result is not ok and has an E201 diagnostic with path "models/b.yml";
  and given instead entities "client" (schema core) in a.yml and "Client" (schema sales) in b.yml, the result is still not ok with an E201 at models/b.yml;
  and given "client" in schema core and "account" in schema sales, the compile is ok with nodes entity.shop.client and entity.shop.account
```
