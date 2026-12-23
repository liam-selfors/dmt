# T-SQL mapping

**Capabilities** (all variants: `dialect` `tsql`; quotes `[` and `]`;
`max_identifier_length` 128):

| | sqlserver | synapse | fabric |
| --- | --- | --- | --- |
| `modes` pk / unique / fk / check | native / native / native / native | informational / informational / — / — | informational / informational / informational / — |
| `defaults` pk / unique / fk / check | native ×4 | informational, informational, test, test | informational ×3, test |
| `inline` (all kinds) | true | pk, unique true | false |
| `alter_add` | all true | pk, unique true | pk, unique, fk true |
| `fk_actions`, `transactional_ddl` | true, true | false, false | false, false |
| `indexes`, `identity`, `comments` | true, true, true | true, true, false | false, false, false |
| `alter_type`, `rename_column` | true, true | true, true | false, false |

("—" means `[]`.)

**Types**:

| Logical | sqlserver | synapse | fabric |
| --- | --- | --- | --- |
| string | NVARCHAR(MAX) | NVARCHAR(4000) | VARCHAR(8000) |
| string(n) | NVARCHAR(n), NVARCHAR(MAX) if n > 4000 | NVARCHAR(n); n > 4000 raises `UnsupportedOperation` | VARCHAR(n), n ≤ 8000 else `UnsupportedOperation` |
| char(n) | NCHAR(n) | NCHAR(n) | CHAR(n) |
| smallint / integer / bigint | SMALLINT / INT / BIGINT | same | same |
| decimal(p,s) | DECIMAL(p,s) | same | same |
| float32 / float64 | REAL / FLOAT | same | REAL / FLOAT |
| boolean | BIT | BIT | BIT |
| date / time | DATE / TIME | DATE / TIME | DATE / TIME(6) |
| timestamp / timestamp_tz | DATETIME2 / DATETIMEOFFSET | DATETIME2 / DATETIMEOFFSET | DATETIME2(6) / `UnsupportedOperation` |
| binary / binary(n) | VARBINARY(MAX) / VARBINARY(n) | VARBINARY(8000) / VARBINARY(n) | VARBINARY(8000) / VARBINARY(n) |
| json | NVARCHAR(MAX) | NVARCHAR(4000) | VARCHAR(8000) |
| uuid | UNIQUEIDENTIFIER | UNIQUEIDENTIFIER | UNIQUEIDENTIFIER |
| geography | GEOGRAPHY | `UnsupportedOperation` | `UnsupportedOperation` |

array and struct raise `UnsupportedOperation` everywhere.
`logical_type`: `INT` → integer; `FLOAT` → float64; `BIT` → boolean;
`DATETIME2(…)` → timestamp; `DATETIMEOFFSET(…)` → timestamp_tz;
`UNIQUEIDENTIFIER` → uuid; `NVARCHAR(MAX)`/`VARCHAR(MAX)` → string;
`NVARCHAR(n)`/`VARCHAR(n)` → string(n); `NCHAR(n)` → char(n);
`VARBINARY(MAX)` → binary; `MONEY` → decimal(19,4); `DATETIME` →
timestamp; `TINYINT` → smallint.

**Renderers** (differences from the base):

| Method | T-SQL |
| --- | --- |
| `identity_clause` | `IDENTITY(1,1)` |
| `column_definition` | `<c> <type>[ IDENTITY(1,1)][ CONSTRAINT df_<table>_<c> DEFAULT <d>][ NOT NULL \| NULL]` (always explicit `NULL`/`NOT NULL`) |
| `render_default` | `true`/`false` → `1`/`0`; `current_date` → `CAST(GETDATE() AS DATE)` |
| `constraint_body` informational pk / unique | `PRIMARY KEY NONCLUSTERED (<cols>)` / `UNIQUE NONCLUSTERED (<cols>)`, suffix ` NOT ENFORCED` |
| `create_schema(s)` | `IF SCHEMA_ID(<sql_string s>) IS NULL EXEC('CREATE SCHEMA <s>')` |
| `add_column` | `ALTER TABLE <rel> ADD <column_definition>` |
| `alter_column_type` / `alter_column_nullable` | `ALTER TABLE <rel> ALTER COLUMN <c> <type> NULL\|NOT NULL` |
| `alter_column_default` | `ALTER TABLE <rel> DROP CONSTRAINT df_<table>_<c>` (when the old column had a default) then `ALTER TABLE <rel> ADD CONSTRAINT df_<table>_<c> DEFAULT <d> FOR <c>` (when the new one has one) |
| `rename_column` | `EXEC sp_rename '<schema>.<table>.<old>', '<new>', 'COLUMN'` |
| `rename_table` | `EXEC sp_rename '<schema>.<table>', '<new>'`; synapse: `RENAME OBJECT <rel> TO <new>` |
| `drop_index(n, name)` | `DROP INDEX <name> ON <rel>` |
| `comment_table` / `comment_column` | one statement: `IF EXISTS (SELECT 1 FROM sys.extended_properties WHERE major_id = OBJECT_ID(<rel string>) AND minor_id = <0 or COLUMNPROPERTY(...,'ColumnId')> AND name = N'MS_Description') BEGIN EXEC sp_updateextendedproperty <args> END ELSE BEGIN EXEC sp_addextendedproperty <args> END`, with `<args>` `@name = N'MS_Description', @value = N<sql_string>, @level0type = N'SCHEMA', @level0name = N<sql_string schema>, @level1type = N'TABLE', @level1name = N<sql_string table>[, @level2type = N'COLUMN', @level2name = N<sql_string c>]` (names unquoted, as SQL strings) |
| `limit_query(sql, n)` | `SELECT TOP <n> * FROM (<sql>) dmt_s` |
| `grant(n, g)` / `revoke` | `GRANT <PRIV> ON <rel> TO <quoted role>` / `REVOKE ... FROM ...`; `all` → `SELECT, INSERT, UPDATE, DELETE` |

**Physical options** are read from `node.physical[<variant>]` (`{}` when absent; other keys of `physical` belong to other platforms): sqlserver `data_compression` (`none`, `row`,
`page`: ` WITH (DATA_COMPRESSION = <V>)`); synapse `distribution`
(`round_robin`, `hash`, `replicate`), `distribution_column` (required
with `hash`), `index` (`clustered_columnstore` default, `heap`, or a
list of columns for a clustered index), rendered ` WITH (DISTRIBUTION =
HASH(<c>)|ROUND_ROBIN|REPLICATE, CLUSTERED COLUMNSTORE INDEX|HEAP|CLUSTERED
INDEX (<cols>))`; fabric: none.

`<d>` in `column_definition` and `alter_column_default` is `render_default(default)`, or the default text as given when the column's `default_sql` is true (`dialect-core` R-DCORE-012).
