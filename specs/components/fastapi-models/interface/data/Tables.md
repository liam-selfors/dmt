# `tables.py`

```
metadata: sqlalchemy.MetaData
TABLES: dict      # table_key -> sqlalchemy.Table, every entity of the manifest
REFERENCES: dict  # (schema, table, constraint name) -> refusal code
```

A column's `key` is its declared name, and its name the stored one: the
lower-case name when the dialect does not quote it, else the name as
declared; so for schemas, tables and constraints. Each table has its
primary key and its foreign keys, so that `join` finds them. A database
named in the model is left out: the app's URL names it.

| Logical type | SQLAlchemy type |
| --- | --- |
| `string`, `char` | `String(n)`, `CHAR(n)` |
| `smallint`, `integer`, `bigint` | `SmallInteger`, `Integer`, `BigInteger` |
| `decimal(p,s)` | `Numeric(p, s)` |
| `float32`, `float64` | `Float(24)`, `Float(53)` |
| `boolean`, `date`, `time`, `uuid`, `json` | `Boolean`, `Date`, `Time`, `Uuid`, `JSON` |
| `timestamp`, `timestamp_tz` | `DateTime()`, `DateTime(timezone=True)` |
| `binary` | `LargeBinary` |
| `geography`, `array`, `struct` | `NullType`, values as the driver gives them |
