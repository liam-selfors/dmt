# `PackageSpec`

A frozen dataclass, fields in this order:

```json
{"kind": "git", "location": "https://example.com/org/dims.git",
 "revision": "v1.2.0", "subdirectory": null}
```

`kind` is `local` or `git`. For `local`, `location` is the path as
written and `revision`/`subdirectory` are `null`.
