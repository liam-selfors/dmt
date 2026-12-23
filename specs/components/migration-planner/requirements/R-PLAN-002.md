# R-PLAN-002

**R-PLAN-002** — `plan` MUST compute changes with `diff-engine`'s `diff(manifest, catalog, dialect, modes, previous=previous)` and render every change into steps, one step per SQL statement, all statements of one change sharing its kind and classification. `alter_column_type` MUST get as `old` the catalog column the change is about: the one whose name equals, ignoring case, the desired column's name, or its `renamed_from` when the same change set renames it.
