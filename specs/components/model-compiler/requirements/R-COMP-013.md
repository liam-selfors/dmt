# R-COMP-013

**R-COMP-013** — Foreign key defaults: `name` MUST be `fk_<entity>_<referenced node name>`, with `_<n>` appended (2, 3, …) for the second and later foreign keys of one entity to the same node; `cardinality` MUST be `one_to_one` when `columns` equals the child's primary key or one of its unique keys (as a set), else `many_to_one`; `optional` MUST be true when any child column is nullable. `on_delete` and `on_update` default to `no_action`.
