# AC-REV-016

Covers: R-REV-003
Kind: generated-test

```gherkin
Given a catalog with table shop.t (columns id bigint, a integer), primary key "t pkey" [id], unique key "t-a" [a], and the indexes ix_1 [a], ix_2 [a] and ix_3 [id]
When to_model_files is called
Then primary_key is ["id"], unique_keys is [{"columns": ["a"]}], and the indexes have the names ix_1, ix_2 and ix_3
When to_model_files is called with keep_constraint_names False and keep_index_names False
Then the indexes are [{"columns": ["a"]}, {"name": "ix_2", "columns": ["a"]}, {"columns": ["id"]}]
```
