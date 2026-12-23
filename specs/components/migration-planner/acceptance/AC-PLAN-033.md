# AC-PLAN-033

Covers: R-PLAN-005
Kind: generated-test

The dialect is the duckdb dialect from dialect-registry. An in-memory DuckDB database holds, made by that dialect's `create_table` and `create_index`: main.parent with columns parent_id bigint (primary key) and kind string(40); main.child with columns child_id bigint identity (primary key), parent_id bigint and note string(40), the index ix_child_note on note, and the foreign key fk_child_parent [parent_id] to parent [parent_id] in native mode; and main.node with columns node_id bigint (primary key) and up_id bigint, with the foreign key fk_node_up [up_id] to node [node_id] in native mode. parent holds (1, 'a') and (2, 'b'); child holds three rows inserted with only parent_id and note given, (1, 'x'), (2, 'y') and (1, 'z'); node holds (1, NULL) and then (2, 1). The catalog is that database introspected with the dialect's introspection queries and `build_catalog`.

```gherkin
Given the manifest of those three entities with fk_child_parent's mode set to test
When plan runs and each step's statements are executed in order between BEGIN and COMMIT
Then plan raises nothing; the steps for child are one rebuild_table step classified safe, with no drop_constraint step before it; the plan's warnings include "rebuilding main.child: duckdb can't drop the foreign key fk_child_parent (parent_id) to main.parent, so the table is recreated without it and every row is copied"; has_destructive is false; nothing fails; child keeps its rows with child_id 1, 2, 3; duckdb_constraints() lists no FOREIGN KEY on child; duckdb_indexes() lists ix_child_note on child; a row then inserted into child with only parent_id 99 and note 'w' gets child_id 4; and planning again against a fresh introspection has no steps
And with fk_child_parent removed from the manifest instead, the steps for child are likewise one safe rebuild_table step whose reason starts "duckdb can't drop the foreign key " and contains "(parent_id) to main.parent", every statement executes, and child has no FOREIGN KEY
And with fk_node_up's mode set to test instead, the steps for node are one safe rebuild_table step, every statement executes, node keeps (1, NULL) and (2, 1), and node has no FOREIGN KEY
And with fk_child_parent's mode set to test and child's column note dropped too, the steps for child are one rebuild_table step classified destructive
```
