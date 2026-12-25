# AC-SCH-011

Covers: R-SCH-008
Kind: generated-test

```gherkin
Given a model file whose entity has an index {columns: [label], postgres: {method: gin, opclass: [gin_trgm_ops]}}
When validated with json_schema()
Then there are no issues, and also none for postgres: {opclass: [null]} or postgres: {}
And postgres: {method: gin, ops: [x]} gives an issue "unknown key ops" at /entities/0/indexes/0/postgres, method: gin directly on the index gives "unknown key method" at /entities/0/indexes/0, and postgres: {opclass: [1]} gives an issue at /entities/0/indexes/0/postgres/opclass/0
```
