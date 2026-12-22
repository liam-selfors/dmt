# Api

The `api` section of a model file: the HTTP API of the project. Every
key is optional unless it says required, and a key not listed is an
error. "Column" below is a column name; a "code" matches
`^[a-z][a-z0-9_]*$`; an import path matches
`^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*$`.

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `title` | string | the project name | Title of the app. |
| `current_user` | mapping with the one required key `entity`, a ref | none | The entity a signed-in user is a row of. |
| `not_found` | mapping of entity name to code | `{}` | Refusal code when a row of that entity is missing. Default `unknown_<entity>`. |
| `max_body_bytes` | integer, at least 1 | `1048576` | A larger request body is refused. |
| `resources` | list of Resource | `[]` | Table routes. |
| `routes` | list of Route | `[]` | Routes bound to Python functions. |
| `shapes` | mapping of shape name to a non-empty mapping of field name to Field | `{}` | Request and response objects. A shape name matches `^[A-Z][A-Za-z0-9]*$`, a field name `^[A-Za-z][A-Za-z0-9_]*$`. |

## Path

A string that matches `^(/([A-Za-z0-9._~-]+|\{<name>\.<name>\}))+$`,
`<name>` being `[A-Za-z_][A-Za-z0-9_]*`. `{<entity>.<column>}` names a
row of the entity by the value of that column.

## Resource

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `entity` | ref | required | The entity served. |
| `path` | Path | required | The list path. |
| `key` | column or non-empty list of columns | the primary key | Names one row in the item path. |
| `columns` | non-empty list of columns | every column not classified `pii`, `restricted` or `confidential` | Columns returned, in order. |
| `access` | `public`, `signed_in` or `owner` | `signed_in` | Who may call it. |
| `guard` | import path | none | Called with the user's row; false refuses. |
| `owner` | column | none | Holds the key of the user a row belongs to. |
| `operations` | non-empty mapping | required | Any of `list`, `get`, `create`, `update`, `delete`, each a mapping, `{}` when it sets nothing. |

Every operation takes `access` and `guard`, which override the
resource's. `list` also takes `filters` (list of columns), `sort` (list
of columns, each optionally preceded by `-` for descending) and
`page_size` (integer from 1 to 200, default 50). `create` also takes
`columns` (required, non-empty list) and `conflict` (code); `update` also
takes `columns` (required, non-empty list).

## Route

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `name` | string matching `^[a-z][a-z0-9_]*$` | required | Name of the route. |
| `method` | `get`, `post`, `put`, `patch` or `delete` | required | |
| `path` | Path | required | |
| `handler` | import path | required | The function. |
| `access` | `public` or `signed_in` | `signed_in` | |
| `guard` | import path | none | As in Resource. |
| `lock` | ref | none | Table locked against other writers. |
| `body` | shape name | none | |
| `query` | mapping of field name to Field | `{}` | Query parameters. |
| `response` | shape name, or a list of exactly one | none | |
| `status` | integer from 200 to 299 | `200` | Status of a success. |
| `refusals` | mapping of code to an integer from 400 to 499 | `{}` | |

## Field

One of: a string, which is a logical type or a shape name; a list of
exactly one such string; or a mapping with exactly one of `type` (one of
the two forms above) and `column` (`<entity>.<column>`, whose type,
nullability and accepted values the field takes), and optionally
`nullable` (boolean), `required` (boolean, default `true`),
`accepted_values` (non-empty list of strings, numbers and booleans),
`min` and `max` (numbers).
