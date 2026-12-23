# R-COMP-006

**R-COMP-006** — Every column `type` MUST be parsed with `type-system`'s `parse_type` and stored as `format_type` of the result; a `TypeParseError` MUST be `E205` with its message, at the line of the `type` value. A column whose name repeats an earlier one is checked like any other.
