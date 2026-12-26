# AC-PLAN-037

Covers: R-PLAN-020
Kind: generated-test

```gherkin
Given Pg as in AC-PLAN-036 and a manifest with entity core.t (id bigint primary key, label string) whose index ix_l on [label] has postgres {"method": "gin", "opclass": ["gin_trgm_ops"]}
When plan is called with a catalog whose platform lists the opclass gin_trgm_ops (schema ext, method gin, not visible) and no extensions
Then the create_index SQL contains "ext.gin_trgm_ops"
And with the opclass visible it contains "(label gin_trgm_ops)"; with gin_trgm_ops in schemas a and b, neither visible, plan raises PlanError naming "a.gin_trgm_ops" and "b.gin_trgm_ops"; with no such opclass and the manifest declaring pg_trgm in schema ext (not installed), it contains "ext.gin_trgm_ops"; with no such opclass and the manifest declaring btree_gin (no schema) and pg_trgm in schema ext (neither installed), plan raises PlanError containing "the declared extensions go into different schemas" and "such as ext.gin_trgm_ops", while an index whose opclass is written "ext.gin_trgm_ops" plans with "ext.gin_trgm_ops" in its create_index SQL; with no such opclass and nothing declared, plan raises PlanError containing "was not found" and "declare the extension"; and with a catalog whose platform is None it contains "(label gin_trgm_ops)"
```
