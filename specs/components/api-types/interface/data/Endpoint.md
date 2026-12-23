# `Endpoint`

One route of the app.

```json
{"name": "list_price_reading", "kind": "list", "method": "get",
 "path": "/products/{product_slug}/prices",
 "lookups": ["a Lookup"], "access": "public", "guard": null,
 "entity": "entity.shop.price_reading", "columns": ["price", "reading_date"],
 "filters": [], "sort": [{"column": "reading_date", "descending": true}],
 "page_size": 50, "parent": [["product_id", "product_id"]],
 "handler": null, "lock": null, "body": null, "query": [],
 "response": null, "status": 200, "refusals": {}}
```

- `kind` — `list`, `get` or `bound`.
- `method` — lower case.
- `path` — the URL path; `{<param>}` stands for a value, and every param
  is a `param` of a lookup.
- `lookups` — the rows the path names, in path order. A `get`'s row is
  its last lookup, whose `entity` is the endpoint's.
- `access` — `public` or `signed_in`. `guard` — an import path or `null`.
- `entity`, `columns`, `filters`, `sort`, `page_size`, `parent` — for
  `list` and `get` only. `parent` pairs each column of the listed entity
  with the column of the last lookup's row it must equal; `null` when the
  path names no row.
- `handler`, `lock` (an entity's unique id), `body` (a shape name),
  `query` (a list of `Field`), `response`, `refusals` (code to status) —
  for `bound` only. `response` is `{"shape": "Order", "list": false}`.

Column names are in their declared spelling. Required: `name`, `kind`,
`method`, `path`. Defaults: `access` `signed_in`, `page_size` 50, `status`
200, lists `[]`, `refusals` `{}`, the rest `null`.
