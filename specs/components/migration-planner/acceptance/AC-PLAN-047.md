# AC-PLAN-047

Covers: R-PLAN-020
Kind: generated-test

```gherkin
Given Pg as in AC-PLAN-044 and a manifest with entity core.t (id bigint primary key, label string) whose index ix_l on [label] has postgres {"method": "gin", "opclass": ["gin_trgm_ops"]}, nothing declared under extensions
When plan is called with a catalog whose platform is {"postgres": {"extensions": [], "opclasses": [{"name": "gin_trgm_ops", "schema": "ext", "method": "gist", "is_visible": true}], "schemas": ["core", "ext"]}}
Then it raises PlanError containing "operator class gin_trgm_ops for method gin of index ix_l was not found", since the only gin_trgm_ops listed is for gist
```
