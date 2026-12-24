# AC-ORA-010

Covers: R-ORA-008
Kind: generated-test

```gherkin
Given table core.t with column a (boolean, default "true", default_sql true) and column b (boolean, default "true", default_sql false)
When the oracle dialect renders create_table(t, {}) and alter_column_default for a
Then the CREATE TABLE renders a's default as "DEFAULT true" and b's as "DEFAULT 1", and alter_column_default's statements contain "DEFAULT true" (case-sensitive)
```
