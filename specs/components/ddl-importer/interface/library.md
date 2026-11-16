# Library

```
import_ddl(text: str, adapter_type: str, *, default_schema: str = "public", repo_root: str = None) -> ImportResult
```

`ImportResult` is a dataclass with fields `catalog` (a catalog
`Manifest`, nodes as `build_catalog` would produce them) and `warnings`
(list of str).
