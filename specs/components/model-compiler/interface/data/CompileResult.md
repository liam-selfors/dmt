# `CompileResult`

A dataclass, fields in this order:

```json
{"manifest": "a Manifest or null", "diagnostics": []}
```

It has a property `ok`: true when no diagnostic has severity `error`.
`manifest` is `null` exactly when `ok` is false.
