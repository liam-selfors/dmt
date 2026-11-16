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
default to new empty lists and dict fields to new empty dicts.
`dmt_version()` returns `"0.1.0"`.
