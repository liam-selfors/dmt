# AC-PG-015

Covers: R-PG-006
Kind: generated-test

```gherkin
Given dialect() and node core.t with one column id bigint
When validate_physical is called with {"tablespace": ""}, {"tablespace": 3}, {"fillfactor": true}, {"fillfactor": 9}, {"fillfactor": 101} and {"unlogged": 1}
Then each returns exactly one message, "tablespace must be a name" for the first two, "fillfactor must be an integer between 10 and 100" for the next three and "unlogged must be a boolean" for the last
When validate_physical is called with {"unlogged": false}, {"fillfactor": 10} and {"fillfactor": 100}
Then each returns []
When create_table renders the node with physical {"postgres": {"unlogged": false}}
Then its first statement starts with "CREATE TABLE core.t ("
```
