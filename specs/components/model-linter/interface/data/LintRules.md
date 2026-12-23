# Lint rules

Only `entity` nodes are linted. Column-level findings (`column` set) are: `naming-convention` and `no-reserved-words` on a column name, `pii-classification`, `fk-type-match`, and `require-description` for a column. Every other finding is entity-level (`column` `None`); an `fk-index` finding names the foreign key in its message, and a `require-fixture` finding names the constraint in its message. Configuration: `{"rules": {<rule>:
<severity> | {"severity": <severity>, <option>: <value>, ...}}}` with
severity `off` (or `false`, as YAML reads an unquoted `off`), `warn` or
`error`; an omitted rule uses its default.

| Rule | Default | Options | Finding when |
| --- | --- | --- | --- |
| `require-primary-key` | `error` | — | the entity has no primary key |
| `require-description` | `warn` | `columns` (bool, default `false`) | the entity's description is empty or whitespace; with `columns`, also each such column |
| `naming-convention` | `warn` | `case`: `snake` (default), `upper_snake`, `camel`, `pascal`, `any` | an entity or column name does not match `^[a-z][a-z0-9_]*$`, `^[A-Z][A-Z0-9_]*$`, `^[a-z][a-zA-Z0-9]*$` or `^[A-Z][a-zA-Z0-9]*$` respectively |
| `no-reserved-words` | `error` | — | an entity or column name equals, case-insensitively, a word of the reserved list below |
| `pii-classification` | `warn` | `patterns` (list of substrings, replaces the default list) | a column name contains, case-insensitively, a pattern, and its classification is not `pii`, `restricted` or `confidential` |
| `fk-type-match` | `warn` | — | a foreign key column's type text differs from its referenced column's (when the referenced node declares that column) |
| `fk-index` | `warn` | — | a foreign key's columns are not, in order, a leading prefix of the columns of the primary key, a unique key, or an index of the entity |
| `max-columns` | `warn` | `max` (int, default 200) | the entity has more than `max` columns |
| `require-owner` | `off` | — | the entity has no owner |
| `require-fixture` | `off` | — | a constraint of the entity (its primary key, each unique key, each foreign key and each check) is named by no fixture's `constraint`, compared case-insensitively; one finding per such constraint, in the order primary key, unique keys, foreign keys, checks, each in declared order |

Default PII patterns: `email`, `phone`, `ssn`, `social_security`,
`birth`, `dob`, `address`, `first_name`, `last_name`, `full_name`,
`passport`, `tax_id`, `national_id`, `ip_address`.

Reserved words: `all`, `alter`, `and`, `as`, `asc`, `between`, `by`,
`case`, `check`, `column`, `comment`, `connect`, `constraint`,
`create`, `current_date`, `current_timestamp`, `current_user`,
`default`, `delete`, `desc`, `distinct`, `drop`, `else`, `end`,
`false`, `foreign`, `from`, `grant`, `group`, `having`, `in`, `index`,
`insert`, `into`, `is`, `join`, `key`, `level`, `like`, `limit`, `not`,
`null`, `offset`, `on`, `or`, `order`, `partition`, `primary`, `range`,
`references`, `rownum`, `rows`, `select`, `session_user`, `start`,
`sysdate`, `table`, `then`, `to`, `true`, `union`, `unique`, `update`,
`user`, `values`, `when`, `where`, `window`, `with`.
