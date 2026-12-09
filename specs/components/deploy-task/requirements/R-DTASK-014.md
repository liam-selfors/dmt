# R-DTASK-014

**R-DTASK-014** — `dmt plan` MUST print each of the plan's `warnings`, in order, as a line `Warning: <warning>` after `render_sql` and before the `Plan: ...` (or `No changes.`) line, so that a warning such as a constraint added without checking existing rows reaches the person reading the plan and not only `plan.json`. A plan without warnings prints no such line.
