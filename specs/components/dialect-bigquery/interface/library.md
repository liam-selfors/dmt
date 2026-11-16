# Library

```
dialect(variant: str = None, *, quoting: bool = False, repo_root: str = None) -> BigQueryDialect
class BigQueryDialect
```

`BigQueryDialect` subclasses `dialect-core`'s `BaseDialect` (loaded per
the glossary's "Dependency loading"). Everything not stated in
`interface/data/BigQueryMapping.md` or `requirements/` is inherited.
