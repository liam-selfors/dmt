# AC-COMP-032

Covers: R-COMP-024
Kind: generated-test

```gherkin
Given a project whose dmt_project.yml has postgres: {extensions: [pg_trgm]} and an entity candidate with columns id and label and indexes {columns: [label], postgres: {method: GIN, opclass: [gin_trgm_ops]}}, {columns: [id]} and {columns: [id, label], postgres: {opclass: [null, text_pattern_ops]}}
When compile_documents runs
Then the indexes' postgres are {"method": "gin", "opclass": ["gin_trgm_ops"]}, None and {"method": "btree", "opclass": [null, "text_pattern_ops"]}, the manifest's platform is {"postgres": {"extensions": [{"name": "pg_trgm", "schema": null}]}}, and there are no diagnostics
And an index {columns: [label], unique: true, postgres: {method: gin}} gives E220, and {columns: [label], postgres: {opclass: [a, b]}} gives E221 whose message contains "2 operator class(es) for 1 column(s)"
And a project without postgres extensions compiles with platform None
```
