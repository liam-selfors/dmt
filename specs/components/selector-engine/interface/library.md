# Library

```
select(manifest: Manifest, select: list = None, exclude: list = None, *, previous: Manifest = None, repo_root: str = None) -> list
class SelectorError(ValueError)
```

Returns sorted unique ids. `select` and `exclude` are lists of
selector strings exactly as given on the command line (each element may
itself contain several space-separated terms).
