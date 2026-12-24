# Column

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `name` | name | required | |
| `type` | logical type text | — | Exactly one of `type` or `domain` is required. |
| `domain` | domain name | — | Adopt a domain's definition; keys set on the column override the domain's. |
| `nullable` | boolean | `true`, except `false` for a primary key column | |
| `default` | string, number, boolean or `{sql: string}` | `null` | A SQL literal (a number or boolean is used as written) or one of the portable expressions `current_timestamp`, `current_date`; or `{sql: <text>}`, raw SQL for this database, written as it prints it (D16). |
| `identity` | boolean | `false` | Auto-generated integer key. Only valid on `smallint`, `integer` or `bigint`. |
| `primary_key` | boolean | `false` | Shorthand, see Entity. |
| `unique` | boolean | `false` | Shorthand for a single-column unique key named `uq_<entity>_<column>`. |
| `references` | ref expression | `null` | Shorthand for a single-column foreign key to the referenced node's single-column primary key. |
| `description` | string | `""` | Becomes the column comment. |
| `classification` | one of `public`, `internal`, `confidential`, `restricted`, `pii` | `null` | Data classification. |
| `tags` | list of string | `[]` | |
| `accepted_values` | list of scalar | `null` | Allowed values; becomes a check where the dialect supports checks, else an integrity test. |
| `meta` | mapping | `{}` | |
| `renamed_from` | name | `null` | Prior column name. |
