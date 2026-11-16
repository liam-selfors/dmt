# R-SNOW-004

**R-SNOW-004** — `validate_physical` MUST accept exactly the options of `interface/data/SnowflakeMapping.md`, returning `unknown physical option <k>` for other keys and `<k> must be <expected>` (e.g. `cluster_by must be a non-empty list of column names`, `data_retention_time_in_days must be an integer between 0 and 90`, `transient must be a boolean`) for wrong values; `create_table` MUST render the options as that document states.
