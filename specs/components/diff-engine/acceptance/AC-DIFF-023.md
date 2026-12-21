# AC-DIFF-023

Covers: R-DIFF-005
Kind: generated-test

```gherkin
Given a column id integer that is not identity and has no default, and a catalog column id that is identity with default "nextval('s')"
When diff is called
Then there is no change, and warnings holds "cannot change identity of core.orders.id"
```
