# R-COMP-018

**R-COMP-018** — Source tables MUST become nodes with `resource_type` `source`, `source_name`, `schema` and `database` from their source, parsed column types (R-COMP-006), and their declared primary and unique keys (named as R-COMP-007 and R-COMP-008, with the table name in place of the entity). A key column that the table does not declare is `E211`, as R-COMP-014 has it for an entity, unless the table declares no columns at all, when its keys are kept as written. They are never given foreign keys.
