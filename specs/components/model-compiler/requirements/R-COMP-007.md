# R-COMP-007

**R-COMP-007** — The primary key MUST come from the entity-level `primary_key` (list or long form) or the column-level `primary_key: true` flags in column order; using both MUST be `E214`. Its name MUST be the long form's `name`, else `pk_<entity>`. Every key column MUST be `nullable: false`; a key column the user explicitly declared `nullable: true` MUST be `E212`.
