# AC-DBX-005

Covers: R-DBX-004
Kind: generated-test

```gherkin
Given options {"partitioned_by": ["d"], "cluster_by": ["d"]}, {"table_properties": {"a": 1}}, {"zorder": ["x"]}, and a node with {"partitioned_by": ["d"], "column_mapping": false, "location": "s3://b/p"}
When validate_physical and create_table are called
Then the invalid options give messages about combining partitioned_by and cluster_by, table_properties and zorder; the valid node renders ") USING DELTA PARTITIONED BY (d) LOCATION 's3://b/p'" with no TBLPROPERTIES
```
