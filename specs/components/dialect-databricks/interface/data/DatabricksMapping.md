# Databricks mapping

**Capabilities** (differences from the base): `dialect` `databricks`;
`modes` primary_key/foreign_key `["informational"]`, unique `[]`, check
`["native"]`; `defaults` primary_key/foreign_key `informational`,
unique `test`, check `native`; `inline` unique/check false; `alter_add`
unique false; `fk_actions` false; `transactional_ddl` false; `indexes`
false; `alter_type` false; `max_identifier_length` 255. Quotes are
backticks.

**Types**: string, string(n), char(n), uuid STRING; smallint SMALLINT;
integer INT; bigint BIGINT; decimal(p,s) DECIMAL(p,s); float32 FLOAT;
float64 DOUBLE; boolean BOOLEAN; date DATE; timestamp TIMESTAMP_NTZ;
timestamp_tz TIMESTAMP; binary, binary(n) BINARY; json VARIANT;
array\<T\> ARRAY\<T'\>; struct\<a:T\> STRUCT\<a: T'\>; time and
geography raise `UnsupportedOperation`.

`normalize_physical` (after the base): `INTEGER` → `INT`; `LONG` →
`BIGINT`; `SHORT` → `SMALLINT`; `REAL` → `FLOAT`; `VARCHAR(n)`/`CHAR(n)`
→ `STRING`; `DEC`/`NUMERIC` → `DECIMAL`; spaces after `:` inside
`STRUCT<...>` removed. `logical_type`: `STRING` → string; `INT` →
integer; `DOUBLE` → float64; `FLOAT` → float32; `TIMESTAMP_NTZ` →
timestamp; `TIMESTAMP` → timestamp_tz; `BINARY` → binary; `VARIANT` →
json; `ARRAY<…>`/`STRUCT<…>` recursively.

**String literals.** Spark SQL reads `'a''b'` as two adjacent literals (`ab`), so `string_literal(v)` is `'` + `v` with `\` → `\\`, `'` → `\'`, newline → `\n`, carriage return → `\r` + `'`.

**Renderers** (differences from the base):

| Method | Databricks SQL |
| --- | --- |
| `column_definition` | base, then ` COMMENT <string_literal>` when described |
| `table_options` | ` USING DELTA`, then ` PARTITIONED BY (<cols>)` or ` CLUSTER BY (<cols>)`, ` LOCATION <string_literal>`, ` COMMENT <string_literal>` when described, then ` TBLPROPERTIES (<k> = <v>, ...)` |
| `create_table` | base, except checks are emitted only as `add_constraint` statements after the `CREATE TABLE`, and no `comment_*` statements are emitted (comments are inline) |
| `comment_column(n, c)` | `ALTER TABLE <rel> ALTER COLUMN <c> COMMENT <string_literal>` |
| `alter_column_default` | `ALTER TABLE <rel> ALTER COLUMN <c> SET DEFAULT <d>` / `DROP DEFAULT` |
| `grant(n, g)` / `revoke` | `GRANT <PRIV> ON TABLE <rel> TO \`<principal>\`` / `REVOKE ... FROM \`<principal>\``; `insert`, `update`, `delete` all map to `MODIFY`; `all` to `ALL PRIVILEGES` |
| `create_schema(s, database)` | `CREATE SCHEMA IF NOT EXISTS [<database>.]<s>` |

`TBLPROPERTIES` always includes `'delta.columnMapping.mode' = 'name'`,
`'delta.minReaderVersion' = '2'` and `'delta.minWriterVersion' = '5'`
(needed for column renames and drops) unless `column_mapping` is false,
plus `'delta.feature.allowColumnDefaults' = 'supported'` when any column
has a default, then the user's `table_properties` in key order.

**Physical options** (`physical.databricks`): `partitioned_by` (list of
column names); `cluster_by` (list of column names; not together with
`partitioned_by`); `location` (string); `table_properties` (mapping of
string to string); `column_mapping` (bool, default true).
