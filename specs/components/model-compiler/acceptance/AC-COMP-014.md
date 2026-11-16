# AC-COMP-014

Covers: R-COMP-014
Kind: generated-test

```gherkin
Given an entity with columns Id and name, primary_key [id], an index on [nme], and a unique key on [NAME]
When compile_documents runs
Then the primary key columns are stored as ["Id"], the unique key as ["name"], and the index gives E211 naming nme
```
