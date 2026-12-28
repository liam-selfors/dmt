# R-DUCK-014

**R-DUCK-014** — `introspection_queries` and `build_catalog` MUST also give what D21 needs, so that the catalog tells what a model can't hold:

- **Enums.** DuckDB gives an enum column's type as `ENUM('<label>', ...)`, each label a string literal, in the type's order. `build_catalog` MUST pass those labels, unescaped and in that order, to the base as the row's `enum_labels`.
- **Generated columns.** `duckdb_columns()` gives a generated column's expression as its `column_default` as well as its `generation_expression`, and only `is_generated` tells it from a default. The query `columns` MUST read all three, and `build_catalog` MUST pass `generation_expression` to the base as `generated` for a column whose `is_generated` is true, and null for every other.
- **Checks.** Each `checks` row MUST have `columns`, the constraint's `constraint_column_names`.
- **Views.** A query `views` MUST list the views of the given schemas from `duckdb_views()`, internal ones left out, `kind` `view`, in schema, then name order.

An index key that is an expression needs nothing more: its text is not a column of the table, which the base takes as an expression index.
