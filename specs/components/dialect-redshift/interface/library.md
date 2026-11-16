# Library

```
dialect(variant: str = None, *, quoting: bool = False, repo_root: str = None) -> RedshiftDialect
class RedshiftDialect
```

`RedshiftDialect` subclasses `dialect-core`'s `BaseDialect` (loaded per
the glossary's "Dependency loading"). Everything not stated in
`interface/data/RedshiftMapping.md` or `requirements/` is inherited.
