# Snowflake mapping

**Capabilities** (differences from the base): `dialect` `snowflake`;
`modes` primary_key/unique/foreign_key `["informational"]`, check `[]`;
`defaults` primary_key/unique/foreign_key `informational`, check
`test`; `inline.check` false; `alter_add.check` false; `fk_actions`
false; `transactional_ddl` false; `indexes` false;
`max_identifier_length` 255.

**Types** (`render_type`):

| Logical | Snowflake | | Logical | Snowflake |
| --- | --- | --- | --- | --- |
| string | VARCHAR | | float32, float64 | FLOAT |
| string(n) | VARCHAR(n) | | boolean | BOOLEAN |
| char(n) | CHAR(n) | | timestamp | TIMESTAMP_NTZ |
| smallint, integer, bigint | NUMBER(38,0) | | timestamp_tz | TIMESTAMP_TZ |
| decimal(p,s) | NUMBER(p,s) | | binary / binary(n) | BINARY / BINARY(n) |
| date, time | DATE, TIME | | json | VARIANT |
| uuid | VARCHAR(36) | | array\<T\> | ARRAY |
| struct\<…\> | OBJECT | | geography | GEOGRAPHY |

`normalize_physical` (after the base): `VARCHAR`/`STRING`/`TEXT`
without length → `VARCHAR(16777216)`; `TEXT(n)`/`STRING(n)` →
`VARCHAR(n)`; `NUMBER` alone, `INT`, `INTEGER`, `BIGINT`, `SMALLINT`,
`TINYINT`, `BYTEINT` → `NUMBER(38,0)`; `DECIMAL`/`NUMERIC(p,s)` →
`NUMBER(p,s)`; `DOUBLE`, `DOUBLE PRECISION`, `REAL`, `FLOAT4`, `FLOAT8`
→ `FLOAT`; `TIMESTAMP_NTZ(9)`/`DATETIME`/`TIMESTAMP` →
`TIMESTAMP_NTZ`; `TIMESTAMP_TZ(9)` → `TIMESTAMP_TZ`; `TIME(9)` →
`TIME`; `BINARY(8388608)` → `BINARY`; `CHAR(1)`-style lengths kept.

`logical_type` (on normalized text): `NUMBER(38,0)` → `bigint`;
`NUMBER(p,s)` → `decimal(p,s)`; `VARCHAR(16777216)` → `string`;
`VARCHAR(n)` → `string(n)`; `FLOAT` → `float64`; `TIMESTAMP_NTZ` →
`timestamp`; `TIMESTAMP_TZ` and `TIMESTAMP_LTZ` → `timestamp_tz`;
`VARIANT`, `ARRAY`, `OBJECT` → `json`; `BINARY` → `binary`;
`GEOGRAPHY` → `geography`.

**Renderers** (differences from the base):

| Method | Snowflake SQL |
| --- | --- |
| `identity_clause` | `IDENTITY(1,1)` |
| `mode_suffix(kind, "informational")` | ` NOT ENFORCED`, or ` NOT ENFORCED RELY` when the node's `physical.snowflake.rely_constraints` is true |
| `alter_column_default(n, c)` | `... ALTER COLUMN <c> DROP DEFAULT` when the default is removed; setting a default raises `UnsupportedOperation` |
| `grant(n, g)` / `revoke` | `GRANT <PRIV> ON TABLE <rel> TO ROLE <role>` / `REVOKE ... FROM ROLE <role>` |
| `create_schema` | `CREATE SCHEMA IF NOT EXISTS [<database>.]<s>` |

**Physical options** (`physical.snowflake`): `transient` (bool:
`CREATE TRANSIENT TABLE`); `cluster_by` (non-empty list of column
names: ` CLUSTER BY (<cols>)`); `data_retention_time_in_days` (int
0–90: ` DATA_RETENTION_TIME_IN_DAYS = <n>`); `change_tracking` (bool:
` CHANGE_TRACKING = TRUE|FALSE`); `rely_constraints` (bool). Table
options render in that order.
