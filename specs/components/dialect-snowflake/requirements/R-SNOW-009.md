# R-SNOW-009

**R-SNOW-009** — For a node whose `physical.snowflake.pipe_loaded` is true, `add_constraint` and `drop_constraint` of a check and `rebuild_table` MUST raise `UnsupportedOperation` with the message of `interface/data/SnowflakeMapping.md`; `add_constraint` and `drop_constraint` of the other kinds, and every renderer for a node without `pipe_loaded`, MUST be unaffected.
