# R-COMP-003

**R-COMP-003** — Each entity MUST take `folder_config(project, doc.ref.package, doc.ref.rel_dir)` from `project-config` as defaults for `schema`, `tags` (folder tags first, then the entity's, without duplicates), `subject_area`, `owner`, `enabled`, `meta` (entity keys win) and constraint `enforcement` (applied to every key, foreign key and check that leaves `enforcement` unset or `auto`). The schema is then the entity's, else the folder's, else `project.defaults.schema`, else `target.schema`. Entities with `enabled: false` MUST be left out of the manifest.
