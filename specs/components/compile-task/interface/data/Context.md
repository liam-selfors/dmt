# `Context` and `CompileOutcome`

```json
{"project": "a project-config ProjectConfig", "target": "a TargetConfig or null",
 "dialect": "the dialect-registry dialect for target.type, or null",
 "project_dir": "/abs/path", "target_dir": "/abs/path/target"}
```

`CompileOutcome`: `{"manifest": Manifest or null, "diagnostics": [model-compiler Diagnostic], "ok": bool}`.
