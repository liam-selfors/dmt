# `LogicalType`

```json
{
  "name": "decimal",
  "length": null,
  "precision": 18,
  "scale": 2,
  "element": null,
  "fields": null
}
```

- `name` — the canonical type name: one of `string`, `char`, `smallint`,
  `integer`, `bigint`, `decimal`, `float32`, `float64`, `boolean`,
  `date`, `time`, `timestamp`, `timestamp_tz`, `binary`, `json`, `uuid`,
  `geography`, `array`, `struct`.
- `length` — int or `None`; set only for `string(n)`, `char(n)`,
  `binary(n)`. `None` on `string`/`binary` means unbounded.
- `precision`, `scale` — ints, set only (and always) for `decimal`.
- `element` — a `LogicalType`, set only for `array`.
- `fields` — a tuple of `(name, LogicalType)` pairs in declared order,
  set only for `struct`.
