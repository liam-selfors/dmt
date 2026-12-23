# BigQuery mapping

**Capabilities** (differences from the base): `dialect` `bigquery`;
`modes` primary_key/foreign_key `["informational"]`, unique `[]`, check
`[]`; `defaults` primary_key/foreign_key `informational`, unique/check
`test`; `inline` unique/check false; `alter_add` unique/check false;
`fk_actions` false; `transactional_ddl` false; `indexes` false;
`identity` false; `constraint_names` false; `max_identifier_length` 300. `not_valid` stays
false: BigQuery checks no constraint, so there is nothing to validate later.
`quote_open`/`quote_close` are backticks.

**Types**: string STRING; string(n) STRING(n); char(n) STRING(n);
smallint, integer, bigint INT64; decimal(p,s) NUMERIC(p,s) when
`p - s <= 29` and `s <= 9`, else BIGNUMERIC(p,s); float32, float64
FLOAT64; boolean BOOL; date DATE; time TIME; timestamp DATETIME;
timestamp_tz TIMESTAMP; binary BYTES; binary(n) BYTES(n); json JSON;
uuid STRING(36); array\<T\> ARRAY\<T'\>; struct\<a:T,…\>
STRUCT\<a T', …\>; geography GEOGRAPHY.

`normalize_physical` (after the base): `INTEGER`, `INT`, `SMALLINT`,
`BIGINT`, `TINYINT`, `BYTEINT` → `INT64`; `FLOAT` → `FLOAT64`;
`BOOLEAN` → `BOOL`; `DECIMAL` → `NUMERIC`; `BIGDECIMAL` →
`BIGNUMERIC`; a space after each comma inside parameters is removed.
`logical_type`: `INT64` → bigint; `FLOAT64` → float64; `BOOL` →
boolean; `NUMERIC(p,s)`/`BIGNUMERIC(p,s)` → decimal(p,s); bare
`NUMERIC` → decimal(38,9); `STRING(n)` → string(n); `STRING` → string;
`DATETIME` → timestamp; `TIMESTAMP` → timestamp_tz; `BYTES` → binary;
`ARRAY<…>`/`STRUCT<…>` recursively.

**String literals.** GoogleSQL does not accept a doubled quote inside a quoted string. `string_literal(v)` is `'` + `v` with `\` → `\\`, `'` → `\'`, newline → `\n`, carriage return → `\r` + `'`; a double-quoted literal (labels, principals) is `"` + `v` with `\` → `\\`, `"` → `\"`, newline → `\n`, carriage return → `\r` + `"`.

**Renderers** (differences from the base):

| Method | BigQuery SQL |
| --- | --- |
| `column_definition` | base, followed by ` OPTIONS(description=<string_literal>)` when the description is non-empty |
| primary key item / `add_constraint` (primary key) | `PRIMARY KEY (<cols>) NOT ENFORCED` (never prefixed by `CONSTRAINT <name>`) / `ALTER TABLE <rel> ADD PRIMARY KEY (<cols>) NOT ENFORCED` |
| `drop_constraint(n, "primary_key", name)` | `ALTER TABLE <rel> DROP PRIMARY KEY` |
| `table_options` | partitioning, then clustering, then ` OPTIONS(<k>=<v>, ...)` with `description` (when non-empty) first then the option keys below in table order |
| `comment_table` / `comment_column` | `ALTER TABLE <rel> SET OPTIONS (description=<s>)` / `ALTER TABLE <rel> ALTER COLUMN <c> SET OPTIONS (description=<s>)`; `create_table` emits neither (descriptions are inline) |
| `add_column(n, c)` | base without ` NOT NULL`; a non-nullable column raises `UnsupportedOperation` |
| `alter_column_nullable` | `... ALTER COLUMN <c> DROP NOT NULL`; making a column non-nullable raises `UnsupportedOperation` |
| `grant(n, g)` / `revoke` | `GRANT \`<role>\` ON TABLE <rel> TO <double-quoted principal>` / `REVOKE ... FROM <double-quoted principal>`, with role `roles/bigquery.dataViewer` for `select` and `roles/bigquery.dataEditor` for `insert`, `update`, `delete`, `all` |
| `create_schema(s, database)` | `CREATE SCHEMA IF NOT EXISTS [<database>.]<s>` |

**Physical options** (`physical.bigquery`): `partition_by` (mapping:
`field` a column name, `granularity` one of `day`, `hour`, `month`,
`year`, default `day`; renders ` PARTITION BY <field>` for a `date`
column with granularity `day`, else ` PARTITION BY
TIMESTAMP_TRUNC(<field>, <GRANULARITY>)` for `timestamp_tz`,
`DATETIME_TRUNC` for `timestamp`, `DATE_TRUNC` for `date`; or `field`
plus `range: {start, end, interval}` integers for an integer column:
` PARTITION BY RANGE_BUCKET(<field>, GENERATE_ARRAY(<start>, <end>,
<interval>))`); `cluster_by` (1–4 column names: ` CLUSTER BY <cols>`);
`require_partition_filter` (bool); `partition_expiration_days`
(positive int); `labels` (mapping of string to string, rendered as
`labels=[(<double-quoted k>, <double-quoted v>), ...]`).
