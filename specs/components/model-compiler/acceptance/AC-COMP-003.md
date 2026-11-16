# AC-COMP-003

Covers: R-COMP-003
Kind: generated-test

```gherkin
Given a minimal project "shop" whose dmt_project.yml also has models {"shop": {"finance": {"+schema": "fin", "+tags": ["finance"], "+enforcement": "test"}}}, target schema "main", an entity in models/finance/ with tags ["gl"] and a foreign key, an entity in models/ with no schema, and an entity with enabled false
When compile_project runs
Then the finance entity has schema "fin", tags ["finance", "gl"] and its foreign key enforcement "test"; the top entity has schema "main"; the disabled entity is absent
```
