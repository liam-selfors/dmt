# AC-PLAN-044

Covers: R-PLAN-020
Kind: generated-test

```gherkin
Given a manifest with entity core.t (id bigint primary key, label string) whose index ix_l on [label] has postgres {"method": "gin", "opclass": ["gin_trgm_ops"]}, and a catalog whose platform is {"views": [{"schema": "core", "name": "v", "kind": "view"}]}
When plan is called with a BaseDialect subclass named "duckdb" with capabilities.indexes true
Then it raises no PlanError, the index's create_index SQL has neither "gin" nor "gin_trgm_ops", and the warnings include "index ix_l of core.t: its postgres options are not used on duckdb"
When plan is called with the same catalog and Pg, a BaseDialect subclass named "postgres" with capabilities.indexes true whose create_index writes each column followed by its opclass from the index's postgres, such as "(label gin_trgm_ops)"
Then it raises no PlanError and the create_index SQL contains "(label gin_trgm_ops)", the opclass left as written
```
