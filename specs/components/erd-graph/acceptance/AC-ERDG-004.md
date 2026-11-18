# AC-ERDG-004

Covers: R-ERDG-004
Kind: generated-test

The manifest is a plain dict `{"nodes": {...}}`; every node, column and foreign key is a plain dict holding only the keys listed.

```gherkin
Given node key "entity.p.parent" = {"resource_type": "entity", "name": "parent", "schema": "core", "package": "p", "description": null, "tags": null, "columns": [{"name": "id", "type": "bigint", "description": null}]}
And node key "entity.p.child" = {"unique_id": "entity.p.child", "resource_type": "entity", "name": "child", "schema": "core", "package": "p", "description": "Kids", "tags": ["pii"], "columns": [{"name": "pid", "type": "bigint", "nullable": false, "description": "Parent"}], "foreign_keys": [{"name": "fk_a", "ref_unique_id": "entity.p.parent", "columns": null, "referenced_columns": null}, {"name": "fk_b", "ref_unique_id": "entity.p.parent", "columns": ["pid"], "referenced_columns": ["id"], "optional": true}]}
When build_graph(manifest) is called
Then the parent node has id "entity.p.parent", description "", tags [], and its column id has nullable true and description ""
And the child node has description "Kids", tags ["pii"], and its column pid has nullable false and description "Parent"
And edge "entity.p.child|fk_a" has columns [], referenced_columns [] and optional false
And edge "entity.p.child|fk_b" has columns ["pid"], referenced_columns ["id"] and optional true
```
