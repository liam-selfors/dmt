# `RawDocument`

A dataclass, fields in this order:

```json
{"ref": "a ModelFileRef", "data": {"version": 1, "entities": []},
 "positions": {"": 1, "/version": 1, "/entities": 2, "/entities/0/name": 3}}
```

`data` is the parsed YAML as plain Python values. `positions` maps a
JSON Pointer (RFC 6901: `""` for the root, `/key` and `/index`
segments, `~0`/`~1` escaping) for every mapping value, sequence item and
the root, to the 1-based line where that value starts.
