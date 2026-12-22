# R-DIFF-016

**R-DIFF-016** — Wherever R-DIFF-007 and R-DIFF-009 match checks or indexes by name, the names MUST be compared as the platform stores them: case-insensitively, after cutting each to its first `dialect.capabilities.max_identifier_length` characters. A platform such as PostgreSQL cuts a longer name when it creates the object, so a check or index whose full name is longer than the limit MUST match the catalog's cut name and produce no change. Every change MUST still give the desired object's full name in `detail` for an addition, and the catalog's own name for a drop.
