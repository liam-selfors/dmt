# Library

```
to_model_files(catalog: Manifest, *, fold_case: str = "preserve", keep_constraint_names: bool = True, foreign_key_enforcement: str | None = None) -> dict
write_model_files(files: dict, out_dir: str, *, overwrite: bool = False) -> list
class ReverseEngineerError(ValueError)
```

`to_model_files` returns a dict of relative path (`<schema>/<table>.yml`,
after case folding) to YAML text. `fold_case` is `preserve` or `lower`.
`foreign_key_enforcement`, when given, is written as every foreign key's
`enforcement`.
`write_model_files` returns the written absolute paths, sorted.
