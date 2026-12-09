# R-SNOW-008

**R-SNOW-008** — `add_constraint` of a check whose mode is `native` MUST end with ` ENABLE NOVALIDATE`, and `add_constraint_warning` MUST return the warning of `interface/data/SnowflakeMapping.md` for such a check and `None` for every other kind or mode, so a plan that adds a check to an existing table says that rows already there are not checked. `create_table` MUST declare native checks inline as the base does, without `ENABLE NOVALIDATE`.
