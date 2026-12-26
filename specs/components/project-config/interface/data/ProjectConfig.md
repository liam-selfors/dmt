# `ProjectConfig`

A dataclass, fields in this order:

```json
{"name": "shop", "version": "0.1.0", "project_dir": "/abs/path", "profile": "shop",
 "model_paths": ["models"], "fixture_paths": ["fixtures"], "target_path": "target",
 "packages_install_path": "dmt_packages", "vars": {}, "cli_vars": {},
 "defaults": {"schema": null, "enforcement": "auto", "strict_constraints": false,
              "audit_schema": null, "constraint_validation": "immediate"},
 "models": {}, "lint": {}, "quoting": {"identifier": false},
 "on_apply_start": [], "on_apply_end": [],
 "postgres": {"extensions": [{"name": "pg_trgm", "schema": null}]}}
```

`project_dir` is absolute. Path fields are as written (relative to
`project_dir`). `defaults` always has all five keys; `schema` and
`audit_schema` stay `null` here and are filled from the target by callers.
