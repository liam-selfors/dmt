# Library

```
build_graph(manifest: Manifest, *, plan: dict = None, dbt_links: dict = None) -> dict
```

`plan` is a `plan.json` dict (`migration-planner`'s `plan_to_dict`),
`dbt_links` the result of `dbt-importer`'s `link` keyed by relation key.
The result is an `ErdGraph` dict.

Keys read from `plan`: `steps`, a list of dicts each with `kind` (e.g.
`create_table`, `drop_table`, `add_column`), `unique_id` and
`relation_key` (`<schema>.<name>`, optionally prefixed by
`<database>.`); and `enforcement`, a dict of entity unique id to a dict
of constraint name to mode. `dbt_links` maps a relation key to
`{"sources": [ids], "models": [ids]}`.
