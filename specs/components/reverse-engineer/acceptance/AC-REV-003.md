# AC-REV-003

Covers: R-REV-003
Kind: generated-test

```gherkin
Given a catalog with table core.customer (columns id bigint not null, email string(320); primary key pk_customer [id]; index ix_c [email])
When to_model_files is called with keep_constraint_names False
Then primary_key is ["id"] and the index has name "ix_c"
And when it is called with keep_constraint_names False and keep_index_names False, the index has no name key; and with keep_constraint_names True and keep_index_names False, primary_key is {"columns": ["id"], "name": "pk_customer"} and the index has no name key
```
