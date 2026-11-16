# Library

```
schemas_for(manifest: Manifest, *, extra: list = None) -> list
introspect(connection, dialect, schemas: list, *, database: str = None, repo_root: str = None) -> Manifest
write_catalog(catalog: Manifest, target_dir: str, *, repo_root: str = None) -> None
```

`connection` is a `connectors` `Connection`; `dialect` a `dialect-core`
dialect object.
