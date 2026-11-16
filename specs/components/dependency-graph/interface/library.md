# Library

```
parents(manifest: Manifest, unique_id: str) -> list
children(manifest: Manifest, unique_id: str) -> list
deploy_order(manifest: Manifest) -> list
cyclic_foreign_keys(manifest: Manifest) -> list
neighborhood(manifest: Manifest, unique_ids: list, *, up: int = 0, down: int = 0) -> list
class GraphError(ValueError)
```

`Manifest` is `manifest-types`'. An edge runs from a node to each
distinct node its `foreign_keys` reference (`ref_unique_id`); edges whose
target is not in the manifest are ignored. A foreign key from a node to
itself is not an edge. `up`/`down` accept a non-negative int or `None`
(unlimited). `GraphError` is raised for a unique id not in the manifest.
