# Library

```
dialect(variant: str = None, *, quoting: bool = False, repo_root: str = None) -> SnowflakeDialect
class SnowflakeDialect
```

`SnowflakeDialect` subclasses `dialect-core`'s `BaseDialect` (loaded per
the glossary's "Dependency loading"). Everything not stated in
`interface/data/SnowflakeMapping.md` or `requirements/` is inherited.
