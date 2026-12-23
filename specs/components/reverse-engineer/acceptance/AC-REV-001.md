# AC-REV-001

Covers: R-REV-001
Kind: generated-test

```gherkin
Given a catalog with table core.customer (id bigint not null identity, email string(320) not null, note string default "'x'" described "n"; primary key pk_customer [id]; description "Customers")
When to_model_files is called
Then the result has key "core/customer.yml" whose YAML loads to {"version": 1, "entities": [{"name": "customer", "schema": "core", "description": "Customers", "columns": [{"name": "id", "type": "bigint", "identity": true}, {"name": "email", "type": "string(320)", "nullable": false}, {"name": "note", "type": "string", "default": "'x'", "description": "n"}], "primary_key": {"columns": ["id"], "name": "pk_customer"}}]}
And with a check ck_long added to the table whose expression is "id IN (" followed by the numbers 1000 to 1029 joined with ", " and then ")" (about 200 characters, with a space every few characters), that whole expression appears on a single line of the file's text
And when the catalog also holds tables core.dmt_audit (invocation_id string(36) not null) and core.DMT_DEPLOY_LOCK (lock_name string(512) not null), the result's keys are still exactly ["core/customer.yml"]
```
