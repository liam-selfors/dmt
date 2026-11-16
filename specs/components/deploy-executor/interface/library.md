# Library

```
apply(plan: Plan, connection, dialect, *, manifest: Manifest, audit_schema: str, allow_destructive: bool = False, hooks_start: list = None, hooks_end: list = None, break_lock: bool = False, repo_root: str = None) -> ApplyResult
read_previous(connection, dialect, audit_schema: str, project_name: str, target_name: str, *, repo_root: str = None) -> Manifest
audit_nodes(audit_schema: str, *, repo_root: str = None) -> list
release_lock(connection, dialect, audit_schema: str, project_name: str, target_name: str, *, repo_root: str = None) -> int
class PolicyRefused(Exception)
class LockHeld(Exception)
```

`Plan` is `migration-planner`'s. `read_previous` returns `None` when no
successful apply is recorded or the audit table does not exist.
`release_lock` returns the number of lock rows deleted. `LockHeld` has
attributes `holder` and `acquired_at`.
