# R-COMP-012

**R-COMP-012** — Each foreign key column type and its referenced column type MUST satisfy `type-system`'s `fk_compatible(child, parent)`, else `E210` naming both columns and types. When the referenced source table declares no columns, this check MUST be skipped.
