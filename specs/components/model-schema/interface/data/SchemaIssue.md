# `SchemaIssue`

A frozen dataclass, fields in this order:

```json
{"pointer": "/entities/0/columns/2/nullable", "message": "must be a boolean"}
```

`pointer` is an RFC 6901 JSON Pointer to the offending value (for a
missing key: to the mapping that lacks it; for an unknown key: to that
key's value).
