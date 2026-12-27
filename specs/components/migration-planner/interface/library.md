# Library

```
plan(manifest: Manifest, catalog: Manifest, dialect, *, previous: Manifest = None, select: list = None, strict: bool = False, repo_root: str = None) -> Plan
plan_to_dict(p: Plan) -> dict
write_plan(p: Plan, target_dir: str) -> None
read_plan(path: str) -> Plan
render_sql(p: Plan) -> str
group_steps(steps: list) -> list[StepGroup]
class PlanError(Exception)
```

`dialect` is a `dialect-core` dialect object (it is bound to `manifest`
by `plan`). `select` is a list of entity unique ids or `None` for all.
`PlanError` has attribute `messages` (list of str); `str()` joins them
with newlines.

When the dialect can't render a change of an existing table (it raises
`UnsupportedOperation`), `plan` replaces all of that table's changes
with one `rebuild_table` change rendered by `dialect.rebuild_table`
(R-PLAN-005); it is `destructive` unless R-PLAN-016 makes it `safe`.
