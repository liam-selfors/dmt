# `LogRecord`

One JSON line in `json` format:

```json
{"ts": "2026-11-16T10:00:00.123Z", "level": "info", "event": "apply.step.done",
 "msg": "created table core.customer", "invocation_id": "6f1c…", "step": 3}
```

Keys `ts`, `level`, `event`, `msg`, `invocation_id` always appear first,
in that order, followed by the caller's `fields` in the order given.
`ts` is UTC with millisecond precision and a `Z` suffix.
