# AC-COMP-007

Covers: R-COMP-007
Kind: generated-test

```gherkin
Given entity a with column-level primary_key on id, entity b with primary_key {columns: [x, y], name: pk_bee}, entity c with both forms, and entity d with primary key column k declared nullable true
When compile_documents runs
Then a has primary_key pk_a [id] with id nullable false, b has pk_bee [x, y], c gives E214, d gives E212
```
