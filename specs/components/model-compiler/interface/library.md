# Library

```
compile_project(project: ProjectConfig, target: TargetConfig, *, repo_root: str = None) -> CompileResult
compile_documents(docs: list, project: ProjectConfig, target: TargetConfig, *, repo_root: str = None) -> CompileResult
check_problem(expression: str, columns: list, adapter_type: str = None) -> str
default_problem(text: str, *, raw: bool = False) -> str
```

`compile_project` is `model-file-loader`'s `load_all` followed by
`compile_documents`; a `LoadError` becomes one `E101` diagnostic and no
manifest. `docs` is a list of `model-file-loader`'s `RawDocument`.
`Manifest` and node types are `manifest-types`'.

`check_problem` and `default_problem` say whether the compiler would
refuse one check expression or one default, for a component that writes
model files (R-COMP-025). Each returns `None` when it would accept it, and
otherwise a short reason. `columns` is the list of the entity's column
names, and `adapter_type` a target's type, `None` meaning sqlglot's
default dialect. `text` is the SQL text of a default as a model's string
default, or with `raw` as the text of `{sql: <text>}`.
