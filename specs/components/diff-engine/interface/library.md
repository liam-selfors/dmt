# Library

```
diff(manifest: Manifest, catalog: Manifest, dialect, modes: dict, *, previous: Manifest = None, repo_root: str = None) -> ChangeSet
```

`modes` maps each entity unique id to the `modes` dict of its
`dialect-core` `ResolvedEnforcement`. `catalog` is a catalog `Manifest`
as a dialect's `build_catalog` returns it; `previous` is the glossary's
"Previous manifest". An entity's node in `previous` is the one with its
`unique_id`, so a renamed entity (`renamed_from`) is found under its new
name, never by the catalog's relation key. Only `entity` nodes of `manifest` are compared.
