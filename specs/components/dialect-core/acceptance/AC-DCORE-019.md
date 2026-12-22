# AC-DCORE-019

Covers: R-DCORE-003
Kind: generated-test

```gherkin
Given a node t in schema core with columns id bigint, group string with accepted_values ["a"] and kind string with accepted_values ["b"]
When the module's accepted_value_checks(t) and BaseDialect().accepted_value_checks(t) are called
Then the first gives the expressions "group IN ('a')" and "kind IN ('b')", and the second "\"group\" IN ('a')" and "kind IN ('b')"; the names are ck_t_group_values and ck_t_kind_values in both
And the CREATE TABLE of BaseDialect().create_table(t, {"ck_t_group_values": "native", "ck_t_kind_values": "native"}) contains "CONSTRAINT ck_t_group_values CHECK (\"group\" IN ('a'))"
```
