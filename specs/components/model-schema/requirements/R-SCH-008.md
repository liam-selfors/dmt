# R-SCH-008

**R-SCH-008** — `json_schema()` MUST allow an index to have the key `postgres`, a mapping with only the optional keys `method` (a non-empty string) and `opclass` (a list whose items are each a non-empty string or `null`); any other key under `postgres`, and a `method` or `opclass` directly on the index, MUST give an issue (D18).
