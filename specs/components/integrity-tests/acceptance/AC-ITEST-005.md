# AC-ITEST-005

Covers: R-ITEST-001
Kind: generated-test

```gherkin
Given entities a and b, unique ids entity.shop.a and entity.shop.b, each with one test-mode foreign key
When build_tests is called with the dialect-core BaseDialect and select {"entity.shop.a"}
Then it returns one test, "foreign_key__a__fk_a_x", and no test for b
When build_tests is called with select None
Then it returns the tests for both a and b
```
