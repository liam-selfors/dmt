# R-PLAN-004

**R-PLAN-004** — A foreign key returned by `dependency-graph`'s `cyclic_foreign_keys` whose child is being created MUST be left out of its `create_table` (`foreign_keys=False` for that table) and added in the `add_constraint` phase with `dialect.add_constraint`, together with every other foreign key of that table whose mode is `native` or `informational`, since its `create_table` declares none; if the dialect raises `UnsupportedOperation` for it, `plan` MUST raise `PlanError` `<fk>: foreign key cycle cannot be declared on <dialect>; set enforcement: test`.
