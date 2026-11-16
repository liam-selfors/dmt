# Library

```
build_graph(manifest: Manifest, *, plan: dict = None, dbt_links: dict = None) -> dict
```

`plan` is a `plan.json` dict (`migration-planner`'s `plan_to_dict`),
`dbt_links` the result of `dbt-importer`'s `link` keyed by relation key.
The result is an `ErdGraph` dict.
