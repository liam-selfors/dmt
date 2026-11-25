# AC-PLAN-014

Covers: R-PLAN-005
Kind: generated-test

```gherkin
Given a BaseDialect subclass named "lake" whose capabilities set alter_type false and whose drop_constraint method raises UnsupportedOperation("drop_constraint is not supported on lake"), a catalog holding core.customer (id integer) and core.orders (id integer, amount decimal(10,2), foreign key fk_o_c [id] to core.customer [id]), and a manifest that keeps both tables and that foreign key and widens orders.amount to decimal(12,2)
When plan is called
Then it raises PlanError (not UnsupportedOperation) whose message contains "core.orders", "cannot rebuild on lake" and "drop_constraint is not supported on lake"
```
