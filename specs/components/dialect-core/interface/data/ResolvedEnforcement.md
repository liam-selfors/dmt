# `ResolvedEnforcement`

```json
{"modes": {"pk_orders": "native", "fk_orders_customer": "test"},
 "kinds": {"pk_orders": "primary_key", "fk_orders_customer": "foreign_key"},
 "errors": []}
```

One entry per constraint of the node (primary key, unique keys, foreign
keys, checks, and the checks of `accepted_value_checks`), keyed by
constraint name. `errors` lists human-readable messages.
