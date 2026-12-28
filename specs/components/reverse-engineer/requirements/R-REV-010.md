# R-REV-010

**R-REV-010** — `to_model_files` MUST write an index whose catalog `postgres` is set as an index with `postgres:` holding `method` only when it isn't `btree` and `opclass` only when any entry is not null. `installed_extensions(catalog)` MUST return one line per extension of the catalog platform other than `plpgsql`, `extension <name> is installed in schema <schema>; add it to dmt_project.yml under postgres: extensions if the model needs it`, in name order, and `[]` when the platform is `None` or has no `postgres` (D18).
