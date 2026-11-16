# `InstalledPackage`

A frozen dataclass, fields in this order:

```json
{"name": "dims", "kind": "git", "location": "https://example.com/org/dims.git",
 "revision": "v1.2.0", "commit": "<40-hex>", "path": "/abs/proj/dmt_packages/dims"}
```

`commit` is `null` for local packages.
