# R-TYPE-003

**R-TYPE-003** — `parse_type` MUST raise `TypeParseError` for any text
  that is not a type of R-TYPE-001 or R-TYPE-002: an unknown name, a
  parameter on a type that takes none (e.g. `integer(4)`), a parameter
  out of range, a missing parameter on `char` with empty parentheses,
  unbalanced brackets, a duplicate struct field, or trailing text.
