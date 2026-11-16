# AC-DTASK-011

Covers: R-DTASK-004
Kind: generated-test

```gherkin
Given a minimal project "shop" with a postgres profile pointing at VAR-DMT-TEST-POSTGRES-DSN (skipped when unset) and a unique schema, and entities customer and orders (orders references customer)
When main(["apply", ...]) runs, an orders row with an unknown customer_id is inserted with psycopg, and main(["plan", ...]) runs again
Then apply returns 0, the insert fails with a foreign key violation, and the plan prints "No changes."
```
