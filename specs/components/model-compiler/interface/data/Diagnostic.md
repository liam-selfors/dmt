# `Diagnostic`

A frozen dataclass, fields in this order:

```json
{"severity": "error", "code": "E206", "message": "unresolved reference ref('missing_entity')",
 "path": "models/orders.yml", "line": 12, "node": "entity.shop.orders"}
```

`severity` is `error` or `warning`. `path` is the file's `rel_path` (or
`null`), `line` from `model-file-loader`'s `line_of` (or `null`),
`node` the affected unique id (or `null`). `str()` is
`"<path>:<line>: <severity> <code>: <message>"`, leaving out `<line>:`
when `line` is `null` and `<path>: ` when `path` is `null` (R-COMP-021).
