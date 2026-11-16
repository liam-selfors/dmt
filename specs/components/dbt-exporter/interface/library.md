# Library

```
export(manifest: Manifest, dialect, *, contracts: bool = False, dbt_utils: bool = True, repo_root: str = None) -> dict
```

Returns a dict of relative path to file text. `dialect` (a
`dialect-core` dialect for the target) renders `data_type`s.
