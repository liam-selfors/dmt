# Snowflake mapping

**Capabilities** (differences from the base): `dialect` `snowflake`;
`modes` primary_key/unique/foreign_key `["informational"]`, check
`["native"]` (Snowflake enforces CHECK constraints on standard tables);
`defaults` primary_key/unique/foreign_key `informational`, check
`test`; `fk_actions` false; `transactional_ddl` false; `indexes` false;
`max_identifier_length` 255. `inline` and `alter_add` are the base's
(every kind true).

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
| `add_constraint(n, "check", k, "native")` | `ALTER TABLE <rel> ADD CONSTRAINT <name> CHECK (<expr>) ENABLE NOVALIDATE` (Snowflake refuses `ALTER TABLE ... ADD CHECK` without `ENABLE NOVALIDATE`); other kinds and modes are the base's. Raises `UnsupportedOperation` for a check when the node is `pipe_loaded` |
| `drop_constraint(n, "check", name)` | the base's; raises `UnsupportedOperation` when the node is `pipe_loaded` |
| `rebuild_table(old, new, modes)` | the base's; raises `UnsupportedOperation` when `new` is `pipe_loaded` |
| `add_constraint_warning(n, "check", k, "native")` | `check <name> on <rel> is added with ENABLE NOVALIDATE: Snowflake does not check rows already in the table; run dmt plan --preflight to find them`; `None` for other kinds and modes |

A node is `pipe_loaded` when its `physical.snowflake.pipe_loaded` is
true. Snowflake refuses to add, drop or alter a CHECK constraint while a
Snowpipe pipe loads the table, even a paused one, and dmt does not swap
a table out from under a pipe. The `UnsupportedOperation` message for all
three is `<rel> is loaded by a Snowpipe pipe (physical.snowflake.pipe_loaded): Snowflake cannot add or drop its checks and dmt does not rebuild it; give its checks enforcement: test or change them with the pipe dropped`.
A check's expression cannot be altered in Snowflake; a changed
expression is planned as `drop_constraint` then `add_constraint`
(`diff-engine` R-DIFF-007), which is what Snowflake requires.

**Physical options** (`physical.snowflake`): `transient` (bool:
`CREATE TRANSIENT TABLE`); `cluster_by` (non-empty list of column
names: ` CLUSTER BY (<cols>)`); `data_retention_time_in_days` (int
0–90: ` DATA_RETENTION_TIME_IN_DAYS = <n>`); `change_tracking` (bool:
` CHANGE_TRACKING = TRUE|FALSE`); `rely_constraints` (bool);
`pipe_loaded` (bool: a Snowpipe pipe loads the table; renders nothing).
Table options render in that order.
