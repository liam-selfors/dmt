# Library

```
to_model_files(catalog: Manifest, *, fold_case: str = "preserve", keep_constraint_names: bool = True, foreign_key_enforcement: str | None = None, keep_index_names: bool = True, adapter_type: str | None = None, repo_root: str = None) -> dict
write_model_files(files: dict, out_dir: str, *, overwrite: bool = False) -> list
skipped_tables(catalog: Manifest) -> list[str]
skipped_objects(catalog: Manifest, *, adapter_type: str | None = None, repo_root: str = None) -> list[str]
installed_extensions(catalog: Manifest) -> list[str]
class ReverseEngineerError(ValueError)
```

`to_model_files` returns a dict of relative path (`<schema>/<table>.yml`,
after case folding) to YAML text. `fold_case` is `preserve` or `lower`.
`keep_index_names` decides whether index names are written, apart from
the other constraint names. `foreign_key_enforcement`, when given, is written as every foreign key's
`enforcement`.
`write_model_files` returns the written absolute paths, sorted.
`adapter_type` is the type of the target the catalog was read from. With
it, a check that the compiler would refuse on that target is left out
(R-REV-013); without it (DDL import) every check is written.
`skipped_objects` returns one line for each thing that `to_model_files`
leaves out, as R-REV-013 states.

## What it reads from a catalog

Beyond the fields of `manifest-types`' `Node` and `Column`, a catalog says
some things in `meta` and `platform` (D21). Each may be missing.

- A table node's `meta.unmodelled`: what no model can hold, a list of
  `{"kind", "name", "reason"}`, `kind` being one of `table`, `column`,
  `default` (`name` is then its column's), `primary_key`, `unique`,
  `foreign_key`, `check` and `index`.
- A column's `meta.enum_type`: the name of its enum type. Its `type` is
  then `string` and its `accepted_values` the labels.
- The catalog's `platform["views"]`: a list of `{"schema", "name",
  "kind"}`, `kind` being `view`, `materialized view` or `foreign table`.
