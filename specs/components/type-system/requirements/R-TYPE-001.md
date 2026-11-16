# R-TYPE-001

**R-TYPE-001** — `parse_type` MUST accept, case-insensitively and
  ignoring whitespace around tokens, the canonical names of
  `interface/data/LogicalType.md` with these parameter forms: `string`,
  `string(n)`, `char(n)`, `binary`, `binary(n)` with `1 <= n <= 16777216`;
  `decimal(p,s)` with `1 <= p <= 38` and `0 <= s <= p`; `decimal(p)`
  meaning scale 0; bare `decimal` meaning `decimal(38,0)`;
  `array<T>`; and `struct<name1: T1, name2: T2, ...>` with at least one
  field, field names matching `^[A-Za-z_][A-Za-z0-9_]*$` and unique
  case-insensitively. `char` without a length is `char(1)`. Struct
  field names keep the case written.
