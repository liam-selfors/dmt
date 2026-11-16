# Library

```
read_dbt_manifest(path: str) -> DbtLineage
link(lineage: DbtLineage, relation_keys: list) -> dict
class DbtImportError(ValueError)
```

`link` returns, for each given relation key (sorted), a dict
`{"sources": [<dbt source unique ids>], "models": [<dbt model unique
ids>]}`: the dbt sources whose relation equals it, and every dbt model
that depends on one of those sources directly or through other models.
