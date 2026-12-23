# R-FMOD-002

**R-FMOD-002** — A shape field of a logical type MUST accept and write exactly what the table of `Models.md` says, and also enforce the length of `string(n)` and `char(n)`, `min` and `max` (inclusive) and `accepted_values`, which MUST also appear as `enum` in the class's JSON schema. A `timestamp_tz` without an offset and a `timestamp` with one MUST be refused. An error message MUST NOT contain the refused value.
