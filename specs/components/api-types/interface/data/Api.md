# `Api`

```json
{"title": "shop", "user": {"entity": "entity.shop.app_user", "key": "user_id"},
 "max_body_bytes": 1048576,
 "missing": {"entity.shop.app_user": "unknown_user", "entity.shop.product": "unknown_product"},
 "shapes": ["a Shape"], "endpoints": ["an Endpoint"]}
```

`user` is a mapping, or `null` (the default) when the API has no users:
the unique id of the entity and its one primary key column. `missing`
maps the unique id of every entity of the manifest to the code for a
missing row. Defaults: `max_body_bytes` 1048576, `missing` `{}`,
`shapes` and `endpoints` `[]`.
