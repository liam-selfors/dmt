# Library

```
manifest_to_dict(m: Manifest) -> dict
manifest_from_dict(d: dict) -> Manifest
write_manifest(m: Manifest, path: str) -> None
read_manifest(path: str) -> Manifest
node_checksum(n: Node) -> str
relation_key(n: Node) -> str
new_metadata() -> dict
dmt_version() -> str
class ManifestFormatError(ValueError)
```

Every type in `interface/data/` is a mutable dataclass (`eq=True`) with
the fields of its document, in that order, built by keyword; list fields
default to new empty lists and dict fields to new empty dicts. Other defaults: `Column.nullable` true, `Column.identity` false, `ForeignKey.optional` false, `Index.unique` false, every enforcement `auto`, every `on_delete`/`on_update` `no_action`, `ForeignKey.cardinality` `many_to_one`, string fields `""` for `description` and `None` otherwise.
`dmt_version()` returns the package version in `pyproject.toml`, a [PEP 440](https://peps.python.org/pep-0440/) string.
