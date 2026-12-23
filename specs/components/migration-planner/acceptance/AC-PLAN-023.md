# AC-PLAN-023

Covers: R-PLAN-016
Kind: generated-test

The dialect is a BaseDialect subclass named "lake" whose capabilities have constraint_names false and whose drop_constraint method raises UnsupportedOperation("drop_constraint is not supported on lake"). The catalog holds core.t with columns id integer and kind string and check t_kind_check "(kind IN ('a', 'b'))".

```gherkin
Given a manifest whose core.t has the same columns and kind accepted_values ["a", "b", "c"]
When plan is called
Then every step has kind rebuild_table and classification safe, has_destructive is false, summary counts one safe change and no destructive one, the steps' SQL is the dialect's rebuild_table statements, and warnings mentions core.t and "drop_constraint not supported on lake"
Given that manifest with a nullable column note string added to core.t and a description on core.t
When plan is called
Then every step of kind rebuild_table is safe and has_destructive is false
```
