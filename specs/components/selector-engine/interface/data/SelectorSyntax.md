# Selector syntax

```
selection := term (" " term)*            union of terms
term      := atom ("," atom)*            intersection of atoms
atom      := [ ["<n>"] "+" | "@" ] criterion [ "+" ["<n>"] ]
criterion := [method ":"] value
```

| Method | Matches nodes whose … | Value |
| --- | --- | --- |
| *(none)* | `name` matches, or `<package>.<name>` matches | wildcard pattern |
| `tag` | `tags` contains a matching tag | wildcard pattern |
| `path` | `original_file_path` equals the value, or starts with the value followed by `/` | path, `/`-separated, trailing `/` ignored; wildcards allowed |
| `package` | `package` matches | wildcard pattern |
| `schema` | `schema` matches | wildcard pattern |
| `subject_area` | `subject_area` matches | wildcard pattern |
| `source` | is a source table and `<source_name>` or `<source_name>.<name>` matches | wildcard pattern |
| `resource_type` | `resource_type` equals | `entity` or `source` |
| `state` | is `new`, or is `new` or `modified`, per `state-compare` against `previous` | `new` or `modified` |

Wildcard patterns use `fnmatch` syntax and match case-insensitively.
Graph operators use `dependency-graph`'s `neighborhood`: `+c` adds all
parents (referenced nodes), `<n>+c` parents up to `n` hops, `c+` all
children (referencing nodes), `c+<n>` children up to `n` hops; `@c` adds
all children of `c` and all parents of each of those children.
