# R-PLAN-002

**R-PLAN-002** — `plan` MUST compute changes with `diff-engine`'s `diff(manifest, catalog, dialect, modes, previous=previous)` and render every change into steps, one step per SQL statement, all statements of one change sharing its kind and classification.
