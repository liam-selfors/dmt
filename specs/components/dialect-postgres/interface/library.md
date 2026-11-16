# Library

```
dialect(variant: str = None, *, quoting: bool = False, repo_root: str = None) -> PostgresDialect
class PostgresDialect
```

`PostgresDialect` subclasses `dialect-core`'s `BaseDialect` (loaded per
the glossary's "Dependency loading") and overrides only what
`requirements/` states; everything else is inherited.
