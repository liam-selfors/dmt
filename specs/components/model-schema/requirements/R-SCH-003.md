# R-SCH-003

**R-SCH-003** — `validate` MUST additionally report, with message `exactly one of type or domain is required`, every column (of an entity, template or source table) that has both or neither of `type` and `domain`; and, with message `columns must not be empty`, every entity with an empty `columns` list and no `templates`.
