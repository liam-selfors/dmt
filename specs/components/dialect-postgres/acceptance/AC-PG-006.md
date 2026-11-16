# AC-PG-006

Covers: R-PG-006
Kind: generated-test

```gherkin
Given options {"unlogged": true, "fillfactor": 70, "tablespace": "fast"} on node core.t (one column id bigint), and options {"unlogged": "yes", "fillfactor": 5, "colour": 1}
When validate_physical and create_table are called
Then the first validates with [] and create_table starts with "CREATE UNLOGGED TABLE core.t (" and its first statement ends with ") WITH (fillfactor=70) TABLESPACE fast";
  the second returns three messages mentioning unlogged, fillfactor and colour
```
