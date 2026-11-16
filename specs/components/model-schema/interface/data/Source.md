# Source

`name`, `database` (optional), `schema` (required), `description`, and
`tables`: a list of mappings with `name`, `description`, `columns` (a
list of Column, may be empty), `primary_key`, `unique_keys`. A source
table is never deployed, altered or tested for its own constraints.
