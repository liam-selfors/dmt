# Migration Planner — Non-Functional Constraints

- **Pure** except `write_plan`/`read_plan`. Standard library only.
- **Deterministic.** Equal inputs give byte-identical `plan.json` apart
  from `metadata`.
- **Idempotent by construction.** Applying a plan and planning again
  against the resulting catalog gives a plan with no steps (verified on
  DuckDB and PostgreSQL by `deploy-task`).
