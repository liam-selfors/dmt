# AC-PLAN-034

Covers: R-PLAN-005
Kind: generated-test

The database and catalog are those of AC-PLAN-033: main.parent with columns parent_id bigint (primary key) and kind string(40); main.child with columns child_id bigint identity (primary key), parent_id bigint and note string(40), the index ix_child_note on note, and the foreign key fk_child_parent [parent_id] to parent [parent_id] in native mode; and main.node with columns node_id bigint (primary key) and up_id bigint, with the foreign key fk_node_up [up_id] to node [node_id] in native mode. parent holds (1, 'a') and (2, 'b'); child holds three rows inserted with only parent_id and note given, (1, 'x'), (2, 'y') and (1, 'z'); node holds (1, NULL) and then (2, 1). The catalog is that database introspected with the dialect's introspection queries and `build_catalog`.

```gherkin
Given main.owner (owner_id bigint primary key) holding (7) added to the database and the manifest, and child given a column owner_id bigint (filled with 7 on every row) and a second native foreign key fk_child_owner [owner_id] to owner [owner_id] before the rows are inserted, and the manifest of those entities with fk_child_parent's mode set to test
When plan runs and each step's statements are executed in order between BEGIN and COMMIT
Then the steps for child are the statements of one rebuild, each a rebuild_table step classified safe; after it is executed duckdb_constraints() lists exactly one FOREIGN KEY on child, referencing owner; inserting into child a row with parent_id 99 and owner_id 7 succeeds; inserting one with owner_id 99 fails as a foreign key violation; and planning again against a fresh introspection has no steps
And with child keeping fk_child_parent native and a check ck_child_note "note <> ''" added instead (which duckdb can only add by rebuilding), the steps for child are the statements of one rebuild, each a rebuild_table step; after it is executed fk_child_parent is still listed on child, inserting a row with parent_id 99 fails as a foreign key violation, and planning again has no steps
And with a check ck_node_pos "node_id > 0" added to node while fk_node_up stays native, plan raises PlanError whose messages include "main.node: cannot rebuild on duckdb: the foreign key fk_node_up references its own table, and DuckDB can't keep such a key through a rebuild; set its enforcement to test"
```
