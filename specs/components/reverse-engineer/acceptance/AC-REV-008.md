# AC-REV-008

Covers: R-REV-001
Kind: generated-test

```gherkin
Given a catalog with table core.customer (columns id bigint, email string(320), age integer, each nullable; no primary key; unique key uq_email [email]; check ck_age with expression "age > 0"; unique index ix_u [email]; non-unique index ix_a [age])
When to_model_files is called
Then the entity's keys are, in order, name, schema, columns, unique_keys, checks, indexes, where unique_keys is [{"name": "uq_email", "columns": ["email"]}], checks is [{"name": "ck_age", "expression": "age > 0"}], and indexes is [{"name": "ix_u", "columns": ["email"], "unique": true}, {"name": "ix_a", "columns": ["age"]}]
When to_model_files is called with keep_constraint_names False and keep_index_names False
Then unique_keys is [{"columns": ["email"]}], checks is [{"expression": "age > 0"}], and indexes is [{"columns": ["email"], "unique": true}, {"columns": ["age"]}]
```
