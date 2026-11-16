# AC-DCORE-001

Covers: R-DCORE-001
Kind: generated-test

```gherkin
Given Capabilities like the base but with modes.foreign_key ["informational"], defaults.foreign_key "informational", modes.check [] and defaults.check "test", and a node with primary key pk_t (auto), foreign keys fk_a (auto), fk_b (native), fk_c (test), and check ck_t_1 (auto)
When resolve_enforcement is called with strict False and with strict True
Then modes are pk_t native, fk_a informational, fk_b test, fk_c test, ck_t_1 test; non-strict errors has one message mentioning fk_b and "native";
  strict errors additionally mention fk_c and ck_t_1 and "strict_constraints"
```
