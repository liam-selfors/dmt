# AC-CTASK-013

Covers: R-CTASK-011
Kind: generated-test

```gherkin
Given projects with a postgres target and, where P is a string of 63 letters x:
  A: one entity t with a bigint column id and indexes named P + "a" [id] and P + "b" [id]
  B: entities t and u of one schema, t with a unique key named P + "a" on id and u with an index named P + "b" on id
  C: entities t and u of one schema, t with the check P + "a" "id > 0" and u with the check P + "b" "id > 0"
  D: one entity t with one index named P + "a" [id]
  E: project A with a duckdb target instead
When compile_context runs for each
Then A and B are not ok, each with exactly one E303 whose message contains both names and "63"; and B's names the unique key before the index
And C, D and E are ok with no E303, because a check's name only has to be unique in its table, one long name is no conflict, and DuckDB keeps names of up to 255 characters
```
