# AC-SNOW-012

Covers: R-SNOW-008, R-SNOW-003
Kind: generated-test

```gherkin
Given dialect() and node core.t (database dw) with column amount bigint and check ck_t_amount "amount >= 0"
When add_constraint(t, "check", ck_t_amount, "native"), add_constraint_warning(t, "check", ck_t_amount, "native"), add_constraint_warning(t, "check", ck_t_amount, "test"), add_constraint_warning(t, "unique", <unique key uq_t [amount]>, "informational") and create_table(t, {"ck_t_amount": "native"}) are called
Then add_constraint returns ["ALTER TABLE dw.core.t ADD CONSTRAINT ck_t_amount CHECK (amount >= 0) ENABLE NOVALIDATE"]; the first warning is "check ck_t_amount on dw.core.t is added with ENABLE NOVALIDATE: Snowflake does not check rows already in the table; run dmt plan --preflight to find them" and the other two are None; the first create_table statement is "CREATE TABLE dw.core.t (\n  amount NUMBER(38,0),\n  CONSTRAINT ck_t_amount CHECK (amount >= 0)\n)" and no statement contains "NOVALIDATE"
```
