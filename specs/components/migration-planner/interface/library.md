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
