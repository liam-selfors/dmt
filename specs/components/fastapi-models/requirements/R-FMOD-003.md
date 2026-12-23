# R-FMOD-003

**R-FMOD-003** — The fields of an endpoint's row class MUST be its `columns` in order, each nullable when the column is, with the range, digits and form of its type but without its length, `accepted_values` or NUL check, so that a row written before a rule changed can still be read. Values as SQLAlchemy returns them, such as a `Decimal` for a decimal of scale 0 and an aware `datetime` in any zone, MUST be accepted.
