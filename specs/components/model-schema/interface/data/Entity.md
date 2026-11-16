# Entity

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `name` | name | required | Table name. |
| `schema` | name | project default schema | Target schema. |
| `description` | string | `""` | Becomes the table comment. |
| `subject_area` | string | `null` | Grouping used by the ERD. |
| `tags` | list of string | `[]` | Free tags; selectable with `tag:`. |
| `owner` | string | `null` | Accountable team or person. |
| `meta` | mapping | `{}` | Free metadata, copied verbatim to the manifest and dbt export. |
| `templates` | list of template name | `[]` | Templates whose columns are appended, in list order, after `columns`. |
| `columns` | list of Column | required, non-empty after templates | |
| `primary_key` | list of column name | `[]` | Composite or single key. A column-level `primary_key: true` is the same as listing that one column; using both forms on one entity is an error. |
| `unique_keys` | list of UniqueKey | `[]` | |
| `foreign_keys` | list of ForeignKey | `[]` | |
| `checks` | list of Check | `[]` | |
| `indexes` | list of Index | `[]` | |
| `physical` | mapping of adapter type to mapping | `{}` | Platform options, defined per dialect. The options under the selected target's adapter type are validated by that dialect when the project is compiled for the target; an unknown key is an error. Options for other adapter types are kept but not validated. |
| `grants` | list of Grant | `[]` | |
| `renamed_from` | name | `null` | Prior table name, used by the diff to rename rather than drop and create. |
| `enabled` | boolean | `true` | `false` excludes the entity from the manifest entirely. |
