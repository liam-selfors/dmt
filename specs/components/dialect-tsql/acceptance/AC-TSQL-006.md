# AC-TSQL-006

Covers: R-TSQL-005
Kind: generated-test

```gherkin
Given dialect("synapse") and node core.t (id bigint) with physical {"synapse": {"distribution": "hash", "distribution_column": "id"}}, and options {"distribution": "hash"}, {"index": "bitmap"}, {"data_compression": "page"}
When create_table and validate_physical are called
Then the statement ends with ") WITH (DISTRIBUTION = HASH(id), CLUSTERED COLUMNSTORE INDEX)", and the three options give messages about distribution_column, index and data_compression (unknown for synapse)
```
