# AC-PG-022

Covers: R-PG-010
Kind: generated-test

An enum column can be turned into the text column that a model with other labels asks for, and it converges.

```gherkin
Given a live server at VAR-DMT-TEST-POSTGRES-DSN (skipped when unset) and a fresh schema s with the enum type s.order_status ('new', 'paid') and table s.t (id integer, status s.order_status NOT NULL DEFAULT 'new') holding the row (1, 'paid')
When the statements of alter_column_type for the column status with type string are executed, and introspection_queries([s]) runs and build_catalog reads the rows
Then status has meta.physical_type "VARCHAR", type "string", accepted_values None and default "'new'", and the row still reads 'paid'
```
