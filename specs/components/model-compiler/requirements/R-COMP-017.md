# R-COMP-017

**R-COMP-017** — Within one schema, the names of all primary keys, unique keys, foreign keys, checks and indexes of all entities MUST be unique case-insensitively, else `E217` at the second. For a target of type `postgres`, where a check or a foreign key belongs to its table and only an index has a name of its own in the schema, this holds instead for the primary keys, unique keys and indexes of all entities of the schema together, and for the keys, foreign keys and checks of each entity on its own (D21).
