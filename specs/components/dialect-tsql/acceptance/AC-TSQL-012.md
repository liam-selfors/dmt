# AC-TSQL-012

Covers: R-TSQL-005
Kind: generated-test

```gherkin
Given dialect("synapse") and dialect("sqlserver")
When validate_physical is called with {"distribution": "hash"} and {"distribution": "hash", "distribution_column": "id"} on synapse, and {"distribution": "hash"} and {"data_compression": "row"} on sqlserver
Then synapse gives ["distribution_column is required for hash distribution"] and []; sqlserver gives ["unknown physical option distribution"] and []
And table_options of a node whose physical is {"sqlserver": {"data_compression": "page"}, "synapse": {"distribution": "replicate"}} is " WITH (DATA_COMPRESSION = PAGE)" on sqlserver and " WITH (DISTRIBUTION = REPLICATE, CLUSTERED COLUMNSTORE INDEX)" on synapse
```
