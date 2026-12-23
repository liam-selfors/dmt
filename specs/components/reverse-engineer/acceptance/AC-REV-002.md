# AC-REV-002

Covers: R-REV-002
Kind: generated-test

```gherkin
Given a catalog with core.customer and core.orders whose foreign key fk_o [customer_id] -> table.core.customer [id] has on_delete cascade, and a foreign key to table.other.missing
When to_model_files is called
Then the orders entity foreign_keys are [{"name": "fk_o", "columns": ["customer_id"], "references": "ref('customer')", "referenced_columns": ["id"], "on_delete": "cascade"}, and one referencing ref('missing')]
And with foreign_key_enforcement "native", each of those two foreign keys also has "enforcement": "native" as its last key, and with it omitted neither has an "enforcement" key
```
