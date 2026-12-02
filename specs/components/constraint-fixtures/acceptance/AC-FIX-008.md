# AC-FIX-008

Covers: R-FIX-007
Kind: generated-test

Database, `C`, `M`, modes, dialect and fixtures as in AC-FIX-003.

```gherkin
Given that database
When run_fixtures runs the fixtures
Then one_customer is pass with message "accepted"; orphan_order is pass with message "caught by foreign_key__orders__fk_orders_customer"; negative_amount is fail with a message starting "not rejected by the database; caught by " and containing "ck_orders_amount"; short_email is pass with a message starting "rejected: "; good_order is pass with message "accepted"; email_twice is fail with a message starting "rejected by the database: "

Given a fixture lone_orphan: orders [{id: 9, customer_id: 98, amount: 1}] expect accepted, and a fixture fine: orders [{id: 8, customer_id: null, amount: 1}] expect caught
When run_fixtures runs them
Then lone_orphan is fail with message "caught by foreign_key__orders__fk_orders_customer" and fine is fail with message "accepted and not caught"
```
