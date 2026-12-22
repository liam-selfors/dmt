# Library

```
compile_api(section: dict, manifest: Manifest, package: str, *, repo_root: str = None) -> ApiResult
```

`section` is the value of a model file's `api` key, already valid by
`model-schema`'s `Api.md`. `manifest` holds the project's compiled nodes.
`package` is the project's name: `ref('<entity>')`, a path's
`{<entity>.<column>}`, a field's `column` and a `not_found` key name an
entity of that package; `ref('<package>', '<entity>')` names one of an
installed package. Entity and column names are matched
case-insensitively, and the result holds their declared spelling.
