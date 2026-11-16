# R-TYPE-005

**R-TYPE-005** — `classify_change(old, new)` MUST return `"identical"`
  when the two are equal, and otherwise apply these rules in order:
  1. Strings: `char(n)`, `string(n)`, `string` widen in that direction
  (any `char(n)` → `string(m)` with `m >= n`, `string(n)` → `string(m)`
  with `m > n`, any bounded → `string`); `binary(n)` → `binary(m)` with
  `m > n` and `binary(n)` → `binary` widen. Any other change within the
  string family or within `binary` is `"narrowing"`.
  2. Integers: `smallint` → `integer` → `bigint` widen; the reverse
  narrows. An integer type → `decimal(p,s)` widens when `p - s` is at
  least 5 (`smallint`), 10 (`integer`) or 19 (`bigint`), else narrows.
  3. `decimal(p,s)` → `decimal(p2,s2)` widens when `s2 >= s` and
  `p2 - s2 >= p - s`; any other decimal change narrows. `decimal` →
  an integer type narrows.
  4. `float32` → `float64` widens; `float64` → `float32` narrows;
  `smallint` or `integer` → `float64` widens; any other change between
  an integer or decimal type and a float type narrows.
  5. `date` → `timestamp` and `date` → `timestamp_tz` widen;
  `timestamp` → `date` narrows; `timestamp` ↔ `timestamp_tz` narrows.
  6. `uuid` → `string` or `string(n)` with `n >= 36` widens.
  7. `array<T>` → `array<U>` takes `classify_change(T, U)`.
  8. `struct` → `struct`: narrows if any old field is missing (by
  case-insensitive name) or its type change narrows or is incompatible;
  otherwise widens (fields added or widened).
  9. Anything else is `"incompatible"`.
