# AC-COMP-011

Covers: R-COMP-011
Kind: generated-test

```gherkin
Given customer with primary key [id] and unique key [email], and foreign keys to it with referenced_columns unset, [email], [name], and columns [a, b] with referenced_columns [id]
When compile_documents runs
Then the first resolves to [id], the second is accepted, the third gives E208, the fourth gives E209
```
