# AC-PLAN-024

Covers: R-PLAN-016
Kind: generated-test

The dialect is a BaseDialect subclass named "lake" whose capabilities have constraint_names false and whose drop_constraint method raises UnsupportedOperation("drop_constraint is not supported on lake"). The catalog holds core.t with columns id integer and kind string and check t_kind_check "(kind IN ('a', 'b'))".

```gherkin
Given each of these manifests for core.t, all else unchanged:
  kind accepted_values ["a"];
  kind accepted_values ["a", "c"];
  kind without accepted_values, so its check is only dropped;
  kind accepted_values ["a", "b", "c"] and the column id left out;
  kind accepted_values ["a", "b", "c"] and a new declared check "id > 0"
When plan is called with each
Then every step of kind rebuild_table is classified destructive and has_destructive is true
```
