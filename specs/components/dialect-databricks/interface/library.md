# Library

```
dialect(variant: str = None, *, quoting: bool = False, repo_root: str = None) -> DatabricksDialect
class DatabricksDialect
```

`DatabricksDialect` subclasses `dialect-core`'s `BaseDialect` (loaded
per the glossary's "Dependency loading"). Everything not stated in
`interface/data/DatabricksMapping.md` or `requirements/` is inherited.
