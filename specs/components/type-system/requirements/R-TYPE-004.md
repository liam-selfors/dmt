# R-TYPE-004

**R-TYPE-004** — `format_type` MUST return the canonical text:
  lowercase canonical name; parameters in parentheses with no spaces
  (`string(20)`, `decimal(18,2)`, `char(1)`); `decimal` always with both
  precision and scale; `array<T>` and `struct<a:T,b:U>` with no spaces
  and fields in declared order. For every valid text `x`,
  `format_type(parse_type(x))` MUST equal
  `format_type(parse_type(format_type(parse_type(x))))`.
