# AC-FIX-004

Covers: R-FIX-008
Kind: generated-test

Database, `C`, `M`, modes and `one_customer` as in AC-FIX-003.

```gherkin
Given fixtures one_customer; dup_named (setup [one_customer], customer [{id: 1, email: "d@e.f"}], expect rejected_or_caught, constraint pk_customer); orphan_named (setup [one_customer], orders [{id: 1, customer_id: 99, amount: 5}], expect caught, constraint ck_orders_amount)
When run_fixtures runs with BaseDialect(), then with a BaseDialect subclass whose capabilities set constraint_names false
Then with BaseDialect dup_named is fail with outcome rejected and a message starting "rejected, but the error does not name pk_customer: "; with the subclass dup_named is pass with a message starting "rejected: " and ending " (constraint not checked: duckdb does not report constraint names)"
And in both runs orphan_named is fail with message "caught by foreign_key__orders__fk_orders_customer, none of them ck_orders_amount"
```
