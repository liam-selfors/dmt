# Redshift mapping

**Capabilities** (differences from the base): `dialect` `redshift`;
`modes` primary_key/unique/foreign_key `["informational"]`, check `[]`;
`defaults` primary_key/unique/foreign_key `informational`, check
`test`; `inline.check` false; `alter_add.check` false; `fk_actions`
false; `transactional_ddl` false; `indexes` false;
`max_identifier_length` 127. `not_valid` stays false: Redshift
enforces neither foreign keys nor checks, so there is nothing to
validate later.

**Types**: string VARCHAR(65535); string(n) VARCHAR(n) (n > 65535
raises `UnsupportedOperation`); char(n) CHAR(n); smallint SMALLINT;
integer INTEGER; bigint BIGINT; decimal(p,s) DECIMAL(p,s); float32
REAL; float64 DOUBLE PRECISION; boolean BOOLEAN; date DATE; time TIME;
timestamp TIMESTAMP; timestamp_tz TIMESTAMPTZ; binary VARBYTE(65535);
binary(n) VARBYTE(n); json SUPER; uuid CHAR(36); array, struct SUPER;
geography GEOGRAPHY.

`normalize_physical` (after the base): `CHARACTER VARYING` → `VARCHAR`;
`CHARACTER` → `CHAR`; `NUMERIC` → `DECIMAL`; `INT`/`INT4` → `INTEGER`;
`INT8` → `BIGINT`; `INT2` → `SMALLINT`; `FLOAT8`/`FLOAT` → `DOUBLE
PRECISION`; `FLOAT4` → `REAL`; `BOOL` → `BOOLEAN`; `TIMESTAMP WITHOUT
TIME ZONE` → `TIMESTAMP`; `TIMESTAMP WITH TIME ZONE` → `TIMESTAMPTZ`;
`VARBINARY`/`BINARY VARYING` → `VARBYTE`. `logical_type`:
`VARCHAR(65535)` → string; `VARCHAR(n)` → string(n); `SUPER` → json;
`VARBYTE(65535)` → binary; `VARBYTE(n)` → binary(n); `TIMESTAMPTZ` →
timestamp_tz; `DOUBLE PRECISION` → float64; `REAL` → float32; else base.

**Renderers** (differences from the base):

| Method | Redshift SQL |
| --- | --- |
| `identity_clause` | `IDENTITY(1,1)` |
| `mode_suffix(kind, "informational")` | `""` (Redshift constraints are informational without a keyword) |
| `alter_column_type(n, c)` | `ALTER TABLE <rel> ALTER COLUMN <c> TYPE <type>` when both old and new types are `VARCHAR`; any other change raises `UnsupportedOperation` (the caller passes the old column as keyword `old`) |
| `alter_column_nullable`, `alter_column_default` | raise `UnsupportedOperation` |

**Physical options** (`physical.redshift`): `diststyle` (`auto`,
`even`, `key`, `all`: ` DISTSTYLE <V>`); `distkey` (a column name,
requires diststyle `key` or absent: ` DISTKEY (<c>)`); `sortkey` (non-empty
list of column names); `sortkey_style` (`compound` default or
`interleaved`: ` COMPOUND SORTKEY (<cols>)` / ` INTERLEAVED SORTKEY
(<cols>)`); `backup` (bool: ` BACKUP NO` when false). Table options
render in that order.
