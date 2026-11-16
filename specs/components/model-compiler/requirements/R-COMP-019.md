# R-COMP-019

**R-COMP-019** — The manifest MUST have `metadata` from `manifest-types`' `new_metadata`, `project_name` = `project.name`, `target_name` and `adapter_type` from the target, `defaults` = `{"enforcement": project.defaults["enforcement"], "strict_constraints": project.defaults["strict_constraints"]}`, every enabled entity and every source table as a node, and each node's `original_file_path` = its document's `rel_path`. A column's unset `nullable` is `true`; other unset fields take their defaults in `model-schema`'s interface data documents.
