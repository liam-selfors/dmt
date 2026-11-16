# Library

```
dialect(variant: str = None, *, quoting: bool = False, repo_root: str = None) -> TSQLDialect
class TSQLDialect
```

`variant` is `sqlserver` (the default when `None`), `synapse` or
`fabric`; it is also the adapter type that selected it. `TSQLDialect`
subclasses `dialect-core`'s `BaseDialect`. Everything not stated in
`interface/data/TSQLMapping.md` or `requirements/` is inherited.
