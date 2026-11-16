# AC-SNOW-005

Covers: R-SNOW-004
Kind: generated-test

```gherkin
Given node core.t (column id bigint) with physical {"snowflake": {"transient": true, "cluster_by": ["id"], "data_retention_time_in_days": 1, "change_tracking": true}}, and options {"cluster_by": [], "data_retention_time_in_days": 91, "transient": "y", "zorder": 1}
When create_table is called on the first and validate_physical on the second
Then the statement starts with "CREATE TRANSIENT TABLE core.t (" and ends with ") CLUSTER BY (id) DATA_RETENTION_TIME_IN_DAYS = 1 CHANGE_TRACKING = TRUE"; validate_physical returns four messages naming cluster_by, data_retention_time_in_days, transient and zorder
```
