# R-ITASK-002

**R-ITASK-002** — `dmt import warehouse` MUST connect, introspect the given schemas with `catalog-introspector`, convert with `reverse-engineer` `to_model_files(catalog, fold_case=<flag, default lower for snowflake and oracle targets, preserve otherwise>, keep_constraint_names=<false with --no-constraint-names, else the dialect capabilities.constraint_names>)`, write them under `--out` (relative to the project directory) with `write_model_files(overwrite=--overwrite)`, print each written path and `Imported <n> table(s)`, and return 0.
