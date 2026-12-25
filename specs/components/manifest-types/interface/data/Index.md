# `Index`

```json
{"name": "ix_orders_customer_id", "columns": ["customer_id"], "unique": false}
```

`Index` has one more field, last: `postgres`, `null` by default, or a
mapping `{"method": <str>, "opclass": [<str or null>, ...]}` (D18). The
key is in the JSON only when it is not `null`.

`Manifest` likewise has a last field `platform`, after `api`: `null` by
default, or a mapping of plain JSON values, in the JSON only when it is
not `null`. A desired manifest keeps `{"postgres": {"extensions": [...]}}`
there; a PostgreSQL catalog keeps `{"postgres": {"extensions": [...],
"opclasses": [...]}}`.
