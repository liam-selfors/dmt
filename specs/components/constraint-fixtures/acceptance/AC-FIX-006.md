# AC-FIX-006

Covers: R-FIX-005
Kind: generated-test

Database, `C`, `M`, modes, dialect and fixtures as in AC-FIX-003.

```gherkin
Given that database
When run_fixtures runs good_order
Then the SQL C executed includes, in order, "INSERT INTO core.customer (id, email) VALUES (?, ?)" with params [1, "a@b.c"] and "INSERT INTO core.orders (id, customer_id, amount) VALUES (?, ?, ?)" with params [3, 1, 10]

Given a fixture two_rows: customer [{id: 5, email: "x"}, {id: 6, email: "e@f.g"}] expect rejected
When run_fixtures runs it
Then exactly one INSERT statement was executed for it
```
