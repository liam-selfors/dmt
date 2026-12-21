# `ApplyResult` and `StepResult`

Dataclasses, fields in this order:

```json
{"invocation_id": "…", "status": "success", "started_at": "…Z", "finished_at": "…Z",
 "steps": [{"index": 1, "kind": "create_table", "unique_id": "entity.shop.customer",
            "sql": "CREATE TABLE …", "status": "success", "message": "",
            "duration_ms": 12}]}
```

`status`: `success`, `partial` (every step succeeded except at least one
step in phase `validate`), or `error`. Step `status`: `success`, `error`,
`skipped` (not run after an error), or `rolled_back` (ran inside a
transaction that was rolled back).
