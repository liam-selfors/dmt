# Catalog rows

`introspection_queries` returns a dict mapping each query name below to
SQL whose result columns have exactly these names; a caller runs each and
passes `build_catalog` a dict of the same names to lists of row dicts.
Schema and table values are compared case-insensitively against the
requested schemas.

| Query | Columns |
| --- | --- |
| `tables` | `table_schema`, `table_name`, `comment` |
| `columns` | `table_schema`, `table_name`, `column_name`, `ordinal_position`, `data_type` (full physical text, e.g. `VARCHAR(20)`), `is_nullable` (`YES`/`NO` or bool), `column_default`, `comment`, `is_identity` (`YES`/`NO` or bool), and optionally `enum_labels` (for a column whose type is an enum, the list of its labels in the type's order; else null) and `generated` (the expression of a generated column; else null) (D21) |
| `key_constraints` | `table_schema`, `table_name`, `constraint_name`, `constraint_type` (`PRIMARY KEY` or `UNIQUE`), `column_name`, `ordinal_position` |
| `foreign_keys` | `table_schema`, `table_name`, `constraint_name`, `column_name`, `ordinal_position`, `ref_schema`, `ref_table`, `ref_column`, `on_delete`, `on_update`, and optionally `is_validated` |
| `checks` | `table_schema`, `table_name`, `constraint_name`, `check_clause`, and optionally `is_validated` and `columns` (the list of the columns the check names, D21) |
| `indexes` | `table_schema`, `table_name`, `index_name`, `is_unique`, `column_name` (null for a key that is an expression), `ordinal_position`, and optionally `method` and `opclass` (D18) and `unmodelled` (why no model can hold this index, the same text on each of its rows; else null) (D21) |
| `extensions` (optional) | `name`, `schema` |
| `opclasses` (optional) | `name`, `schema`, `method`, `is_visible` |
| `schemas` (optional) | `schema_name`: every schema in the database, empty ones too, as stored (D19) |
| `views` (optional) | `table_schema`, `table_name`, `kind` (`view`, `materialized view` or `foreign table`) (D21) |

`build_catalog` returns a `Manifest` with `project_name` `null` and one
`table` node per `tables` row, unique id `table.<relation_key>`, columns
in `ordinal_position` order with `type` = `logical_type(data_type)`
(or the normalized physical text when that raises), `meta.physical_type`
= `normalize_physical(data_type)`, `nullable`, `default` =
`normalize_default(column_default)`, `default_printed` = `column_default`
with surrounding whitespace removed (`None` when null; never normalized,
so casts and parentheses stay as the database prints them), `identity`, `description` from
`comment` (`""` when null); keys, foreign keys (`ref_unique_id`
`table.<ref relation key>`, actions lower-cased with spaces as `_`,
`no_action` for null) and indexes, their rows grouped by name and
ordered by `ordinal_position`; and one check for each `checks` row,
never merged. Rows of `key_constraints` and `foreign_keys` may also have
`constraint_id`, any value that tells two constraints of one table apart
when the platform gives both the same name: rows of one table with the
same name and different `constraint_id`s are different constraints. A query name missing from `rows` contributes
nothing. `is_validated` (bool, or `YES`/`NO`) is false for a constraint
that exists but has not been checked against the table's existing rows;
a missing or null value means validated. A table node with at least
one such check or foreign key gets `meta.unvalidated_constraints`: their
names, foreign keys first, each kind sorted by name; other table nodes
have no such key.

Three kinds of column read differently (D21):

- an **enum** column, whose `enum_labels` is a non-empty list, has `type`
  `string`, `accepted_values` the labels in their order, and
  `meta.enum_type` = `data_type` with surrounding whitespace removed;
- a **generated** column, whose `generated` is not null, has `default` and
  `default_printed` `None`, whatever its `column_default`, and
  `meta.generated` = that expression with surrounding whitespace removed;
- an **identity** column has `default` `None`; its `default_printed` is
  still its `column_default`, so a PostgreSQL `serial` column keeps its
  `nextval(...)` there.

What a model can't hold is recorded as `Unmodelled.md` states.
