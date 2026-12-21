# Verbs

| Verb | Component | Description |
| --- | --- | --- |
| init | dmt-init | Create a new dmt project |
| debug | deploy-task | Check configuration and connection |
| deps | compile-task | Install packages |
| parse | compile-task | Validate model files |
| compile | compile-task | Compile the project to target/manifest.json |
| ls | compile-task | List selected nodes |
| lint | compile-task | Check modelling standards |
| plan | deploy-task | Plan the migration for a target |
| apply | deploy-task | Apply the migration to a target |
| test | deploy-task | Run integrity tests |
| unlock | deploy-task | Release a stale deploy lock |
| import | interop-task | Import a warehouse schema or DDL as model files |
| dbt | interop-task | Export dbt sources and contracts, show dbt lineage |
| export | export-task | Export a FastAPI app that serves the model |
| docs | docs-task | Generate or serve the documentation site |
| erd | docs-task | Export the ERD to diagram formats |
| conformance | conformance-task | Verify dmt against a live target |
| clean | compile-task | Remove target/ and installed packages |
| schema | compile-task | Print the model file JSON Schema |
