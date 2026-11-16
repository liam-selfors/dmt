# AC-ITEST-002

Covers: R-ITEST-002
Kind: generated-test

```gherkin
Given entities b and a each with one test-mode foreign key
When build_tests is called
Then the names are "foreign_key__a__fk_a_x" then "foreign_key__b__fk_b_x" and each sql equals BaseDialect integrity_query for it
```
