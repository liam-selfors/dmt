# Library

```
diff(manifest: Manifest, catalog: Manifest, dialect, modes: dict, *, previous: Manifest = None, repo_root: str = None) -> ChangeSet
```

`modes` maps each entity unique id to the `modes` dict of its
`dialect-core` `ResolvedEnforcement`. `catalog` is a catalog `Manifest`
as a dialect's `build_catalog` returns it; `previous` is the glossary's
"Previous manifest". An entity's node in `previous` is the one with its
`unique_id`, so a renamed entity (`renamed_from`) is found under its new
name, never by the catalog's relation key. Only `entity` nodes of `manifest` are compared. An entity is compared
with the catalog `table` node of its relation key, or of the
`renamed_from` one (R-DIFF-001), whether or not `previous` has it;
`previous` decides only whether a catalog table that no entity matches
is dropped (R-DIFF-002) or listed in `unmanaged`. Column types are
compared by their logical `type`; `meta.physical_type` is used only in
messages.
