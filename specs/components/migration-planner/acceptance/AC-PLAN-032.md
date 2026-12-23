# AC-PLAN-032

Covers: R-PLAN-010
Kind: generated-test

The dialect is the duckdb dialect from dialect-registry. An in-memory DuckDB database holds, made by that dialect's `create_table` and `create_index` with the default modes: main.parent with columns id bigint identity (primary key), kind string(40) and note string(40), the index ix_parent_kind on kind, and the unique index ux_parent_note on note; and main.child with columns child_id bigint (primary key) and parent_id bigint, with a foreign key to parent in test mode. parent holds three rows inserted with only kind and note given ('a', 'n'), ('b', 'm') and ('c', 'o'), and child holds (10, 1). The catalog is that database introspected with the dialect's introspection queries and `build_catalog`.

```gherkin
Given the manifest with parent's column label string(40), not nullable, default "'x'", added
When plan runs and each step's statements are executed in order between BEGIN and COMMIT
Then the steps are, in order, the drop_index steps of ix_parent_kind and ux_parent_note, the add_column of label, and their create_index steps; nothing fails; parent's rows keep ids 1, 2, 3 with label 'x'; child still holds (10, 1); duckdb_indexes() lists ix_parent_kind and ux_parent_note on parent; a row then inserted into parent with only kind 'd' and note 'p' gets id 4, and then inserting a row with id 99 and note 'n' fails as a duplicate, so the recreated unique index is still unique; and planning again against a fresh introspection has no steps
And with label nullable and no default instead, the plan is the one add_column step, with no drop_index or create_index
And with note made not nullable instead, the plan drops and recreates both indexes around the alter_column_nullable step and every statement executes
And with note made not nullable while parent also holds a row (5, 'e', NULL) inserted before planning, executing that plan's statements between BEGIN and ROLLBACK after the alter_column_nullable statement fails leaves duckdb_indexes() listing ix_parent_kind and ux_parent_note on parent, and parent's rows unchanged
```
