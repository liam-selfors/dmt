# AC-PLAN-027

Covers: R-PLAN-003
Kind: generated-test

The dialect is a BaseDialect subclass whose drop_index(self, n, name) returns ["DROP INDEX " + name + " ON " + self.relation(n)]. The catalog holds core.old_t with columns id integer and code integer and index ix_t on [id].

```gherkin
Given a manifest whose only entity is shop.t (schema core, the same columns, renamed_from old_t) with index ix_t on [code]
When plan is called
Then the steps have, in this order, one drop_index step in phase drop_constraint whose SQL is "DROP INDEX ix_t ON core.old_t", the rename_table step in phase rename, and one add_index step in phase index
Given that manifest with no index at all
When plan is called
Then the only drop_index step is in phase drop, after the rename_table step, and its SQL is "DROP INDEX ix_t ON core.t"
```
