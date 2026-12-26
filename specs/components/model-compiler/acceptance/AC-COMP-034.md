# AC-COMP-034

Covers: R-COMP-017
Kind: generated-test

The entities p (id integer, primary key), a and b (each with the columns id bigint, the primary key, and n integer) are all in schema shop.

```gherkin
Given a and b each have a check named positive "n > 0" and a foreign key named fk_parent on [n] to p [id]
When compile_documents runs for a target of type postgres
Then there are no diagnostics
When the same documents are compiled for a target of type snowflake
Then there are exactly two E217, one naming positive and one naming fk_parent
Given instead only that a has an index named ix_n on [n] and b has a unique key named IX_N on [n]
When compile_documents runs for a target of type postgres
Then there is exactly one E217
Given instead only that a has both a check "n > 0" and a unique key on [n], each named positive
When compile_documents runs for a target of type postgres
Then there is exactly one E217
```
