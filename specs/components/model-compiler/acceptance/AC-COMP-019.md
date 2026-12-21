# AC-COMP-019

Covers: R-COMP-019
Kind: generated-test

```gherkin
Given a minimal project "shop" with valid model files, target "dev" of type duckdb, project defaults strict_constraints true, and an entity in models/a.yml
When compile_project runs
Then result.ok is true, the manifest project_name is "shop", target_name "dev", adapter_type "duckdb", defaults {"enforcement": "auto", "strict_constraints": true, "constraint_validation": "immediate"},
  metadata.dmt_schema_version 1, and the node original_file_path "models/a.yml"
```
