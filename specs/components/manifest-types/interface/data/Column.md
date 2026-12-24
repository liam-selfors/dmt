# `Column`

```json
{"name": "customer_id", "type": "bigint", "nullable": false, "default": null,
 "identity": false, "description": "", "classification": null, "tags": [],
 "accepted_values": null, "meta": {}, "renamed_from": null}
```

`type` is a logical type's canonical text. `accepted_values` is `null`
or a list of scalars. `default_sql` (boolean, default `false`) marks
`default` as raw SQL for the target (D16); it is written only when true,
and read as `false` when absent. `default_printed` (string or `null`,
default `null`) is set only on catalog columns: the default exactly as
the database prints it, before `normalize_default`; it too is written only
when set.
