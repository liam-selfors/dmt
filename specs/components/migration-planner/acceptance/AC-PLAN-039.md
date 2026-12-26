# AC-PLAN-039

Covers: R-PLAN-022
Kind: generated-test

The dialect is a BaseDialect subclass named "lake" whose capabilities have constraint_names false and whose drop_constraint method raises UnsupportedOperation("drop_constraint is not supported on lake"). The catalog holds core.t with columns id integer and kind string and check t_kind_check "(kind IN ('a', 'b'))".

```gherkin
Given a manifest whose core.t has the same columns and kind accepted_values ["a", "b", "c"], and a catalog whose core.t also has the columns twice (integer, meta.generated "(id * 2)") and state (type "string", accepted_values ["x", "y"], meta {"physical_type": "CORE.MOOD", "enum_type": "core.mood"}) and meta.unmodelled [{"kind": "column", "name": "twice", "reason": "r"}, {"kind": "index", "name": "ix_lower", "reason": "r"}], with state (string, accepted_values ["x", "y"]) in the manifest too
When plan is called
Then every step has kind rebuild_table and classification destructive, has_destructive is true, and warnings has "rebuilding core.t loses the column twice, the index ix_lower, the enum type core.mood of state, which the model can't hold" after the warning that starts "rebuilding core.t: "
Given the same catalog and manifest without twice, state and meta.unmodelled
When plan is called
Then every step has classification safe and no warning contains "loses"
```
