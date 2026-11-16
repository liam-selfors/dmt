# Domain and Template

## Domain

`name`, `type` (required), and optionally `nullable`, `description`,
`classification`, `tags`, `accepted_values`, `checks` (a list of check
expressions in which the token `{column}` stands for the adopting
column's name; each becomes an entity check named
`ck_<entity>_<column>_<n>`).

## Template

`name`, `columns` (a non-empty list of Column).
