# AC-ORA-004

Covers: R-ORA-003
Kind: generated-test

```gherkin
Given dialect() bound to a manifest with customer, and foreign keys on orders with (on_delete set_null), (on_delete restrict), (on_delete set_default) and (on_update cascade)
When constraint_body is called for each with mode native
Then the first ends with "ON DELETE SET NULL", the second has no ON clause, and the last two raise UnsupportedOperation
```
