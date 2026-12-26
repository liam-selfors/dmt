# R-DUCK-014

**R-DUCK-014** — `introspection_queries` and `build_catalog` MUST also give what D21 needs, so that the catalog tells what a model can't hold:

- **Enums.** DuckDB gives an enum column's type as `ENUM('<label>', ...)`, each label a string literal, in the type's order. `build_catalog` MUST pass those labels, unescaped and in that order, to the base as the row's `enum_labels`.
- **Generated columns.** DuckDB gives a generated column's expression as its `column_default`, with nothing that says it is one. A default can't name a column, so `build_catalog` MUST take a column as generated, and pass its `column_default` to the base as `generated`, when that text names a column of the same table: when it holds, outside string literals, an identifier, bare or in double quotes, that equals a column's name ignoring case, that no `(` follows, and that is not a type name (after `::` or `AS`).
- **Checks.** Each `checks` row MUST have `columns`, the constraint's `constraint_column_names`.
- **Views.** A query `views` MUST list the views of the given schemas from `duckdb_views()`, internal ones left out, `kind` `view`, in schema, then name order.

An index key that is an expression needs nothing more: its text is not a column of the table, which the base takes as an expression index.
