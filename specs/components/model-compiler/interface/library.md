# Library

```
compile_project(project: ProjectConfig, target: TargetConfig, *, repo_root: str = None) -> CompileResult
compile_documents(docs: list, project: ProjectConfig, target: TargetConfig, *, repo_root: str = None) -> CompileResult
```

`compile_project` is `model-file-loader`'s `load_all` followed by
`compile_documents`; a `LoadError` becomes one `E101` diagnostic and no
manifest. `docs` is a list of `model-file-loader`'s `RawDocument`.
`Manifest` and node types are `manifest-types`'.
