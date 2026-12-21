# AC-COMP-022

Covers: R-COMP-003
Kind: generated-test

```gherkin
Given a dmt_project.yml with models {"shop": {"+enabled": null, "+schema": null, "+enforcement": null}}, a target with schema main, and an entity t in models/ with column id and primary_key [id]
When compile_project runs
Then it is ok, the manifest holds entity.shop.t with schema "main", and its primary key's enforcement is "auto"
Given a dmt_project.yml with models {"shop": {"legacy": {"+enabled": 0}}} and an entity in models/legacy/ and another in models/
When compile_project runs
Then the manifest holds only the entity in models/
```
