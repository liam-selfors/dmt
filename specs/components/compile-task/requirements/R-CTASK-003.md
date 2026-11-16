# R-CTASK-003

**R-CTASK-003** — `compile_context` MUST call `model-compiler` `compile_project(project, target)`, then for every entity run `dialect.validate_physical` on its options for the dialect (diagnostic `E301`, message prefixed with the option path) and `dialect-core` `resolve_enforcement` with `strict` = `project.defaults["strict_constraints"]` (each error a diagnostic `E302`), both with the entity's file path; `ok` is false when any diagnostic is an error, and then `manifest` is `None`.
