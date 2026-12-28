# What a model can't hold

`build_catalog` sets `meta.unmodelled` on each table node that has
something no model file can say (D21): a list of
`{"kind": <kind>, "name": <name>, "reason": <text>}`. A node with nothing
to list has no such key. The list is ordered by kind as below, and within
a kind as the rows are. A listed `index` is not in the node's `indexes`;
everything else listed also stays where it would be without the list.
`dmt import warehouse` leaves out what is listed, and a plan leaves it
alone.

A **model name** matches `^[A-Za-z_][A-Za-z0-9_$]*$` and is at most 128
characters, as in `model-schema`'s `ModelFile.md`.

| `kind` | Listed when (the first that applies) | `reason` |
| --- | --- | --- |
| `table` | its schema is not a model name | `its schema's name can't be written in a model file` |
| | its name is not a model name | `its name can't be used in a model` |
| | every column of it is listed, or it has none | `none of its columns can be modelled` |
| `column` | its name is not a model name | `its name can't be used in a model` |
| | an earlier column that is not listed has the same name in another case | `its name differs only in case from <that column>` |
| | it is generated | `a generated column can't be modelled yet` |
| | it is not an enum with labels, and `parse_type` refuses its logical type, or `logical_type` or `render_type` raises for it | `type <data_type, trimmed> can't be modelled yet` |
| `default` | its column is not listed, its `default` is not itself one string literal, and a string literal in its `default_printed` holds a backslash or a line break; `name` is the column's | `its SQL has a string with a backslash or a line break` |
| `primary_key`, `unique` | it has a listed column | `it uses the column <c>, which can't be modelled` |
| `foreign_key` | it has a listed column | as above |
| | the table it references is not in `tables`, is listed, or is in a clash group (`meta.case_clash`) | `the table it references, <schema>.<table>, isn't in the imported schemas or can't be modelled` |
| | the columns it references are not, in that order and ignoring case, those of a primary or unique key of the referenced table that is not itself listed | `<schema>.<table> has no primary or unique key on (<columns>)` |
| | `fk_compatible` refuses a pair of its column types | `type <child type> can't reference type <parent type>` |
| `check` | its name is not a model name | `its name can't be used in a model` |
| | its row's `columns` has a listed column | `it uses the column <c>, which can't be modelled` |
| `index` | its row's `unmodelled` is not null | that text |
| | a `column_name` of it is null or is not a column of the table | `an expression or partial index can't be modelled yet` |
| | its name is not a model name | `its name can't be used in a model` |
| | it has a listed column | `it uses the column <c>, which can't be modelled` |

`<c>` is the first listed column of the object, and `name` is the catalog's
name of the table (without its schema), column, constraint or index. A
string literal is `'...'` with `''` for a quote. The types in a foreign
key's reason are the two columns' logical types. `parse_type` and
`fk_compatible` are `type-system`'s, and `<schema>.<table>` and
`(<columns>)`, joined with `, `, are as the row spells them.
