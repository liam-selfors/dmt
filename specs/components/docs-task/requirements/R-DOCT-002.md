# R-DOCT-002

**R-DOCT-002** — `dmt docs generate` MUST compile (1 on failure), load `<target_dir>/plan.json` with `migration-planner` `read_plan` when `--with-plan` (returning 1 with `no plan found: run dmt plan` when absent), compute dbt links with `dbt-importer` when `--dbt-manifest`, write `<target_dir>/catalog.json` via `catalog-introspector` when `--catalog`, call `docs-site` `generate` into `<target_dir>/docs`, print `Docs written to <path>/index.html`, and return 0.
