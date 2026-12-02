# AC-FIX-007

Covers: R-FIX-006
Kind: generated-test

Database, `C`, `M`, modes, dialect and fixtures as in AC-FIX-003.

```gherkin
Given that database
When run_fixtures runs the fixtures
Then one_customer has outcome accepted and caught_by []; orphan_order has outcome caught and caught_by ["foreign_key__orders__fk_orders_customer"] although the committed order (50, 77, 1) already violates that foreign key; negative_amount has outcome caught and its caught_by has one name, which contains "ck_orders_amount"; short_email and email_twice have outcome rejected; good_order has outcome accepted
```
