# AC-COMP-022

Covers: R-COMP-003 R-COMP-005
Kind: generated-test

```gherkin
Given a dmt_project.yml with models {"shop": {"+enabled": null, "+schema": null, "+owner": null, "+subject_area": null, "+enforcement": null}}, a target with schema main, and an entity t in models/ with column id and primary_key [id]
When compile_project runs
Then it is ok, the manifest holds entity.shop.t with schema "main", owner "" and subject_area "", and its primary key's enforcement is "auto"
Given a source table with columns [{name: a, type: integer}, {name: A, type: string}]
When compile_project runs
Then it is not ok and the diagnostics hold exactly one E202, whose node is the source table's unique id
```
