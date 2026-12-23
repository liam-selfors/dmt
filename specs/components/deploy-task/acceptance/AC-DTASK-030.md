# AC-DTASK-030

Covers: R-DTASK-016
Kind: generated-test

The project: a minimal project "shop" with a duckdb file target (schema `main`) and one model file models/shop.yml holding entity `parent` (`parent_id` bigint primary key, `kind` string(40), with an index on `kind`) and entity `child` (`child_id` bigint primary key, `parent_id` bigint, and a foreign key fk_child_parent [parent_id] to parent [parent_id] with enforcement native).

```gherkin
Given that project applied once, with rows (1, 'a') in main.parent and (10, 1) in main.child
When the column label (string(40), not nullable, default "'x'") is added to parent and main(["plan", "--project-dir", dir]) runs
Then it returns 2, stderr has exactly one line with "E502", which starts "models/shop.yml: error E502: Cannot change main.parent: the foreign key fk_child_parent of main.child depends on it" and contains "run dmt apply --select child to rebuild main.child without it", and target/plan.json has no "steps" and one refusal with code "E502", relation_key "main.parent" and column "label"
And main(["apply", "--project-dir", dir]) returns 2, and both tables and their rows are unchanged
And with the column note (string, nullable) added to parent instead, plan returns 0
And with a column extra (integer, nullable) on child applied first and then dropped, plan returns 2 with one E502 refusal for main.child and column extra, whose message starts "Cannot drop main.child.extra: the table's foreign key fk_child_parent depends on it"; and following its advice, with the key's enforcement set to test as well, plan returns 0, and main(["apply", "--project-dir", dir, "--allow-destructive"]) (dropping a column is destructive) returns 0, child keeps its row and has no column extra
And with the foreign key's enforcement set to test and label added, plan still returns 2 with that refusal; following its advice, main(["apply", "--project-dir", dir, "--select", "child"]) returns 0 and main.child keeps (10, 1) with no FOREIGN KEY in duckdb_constraints(); then apply returns 0, parent's row has label 'x', and a fresh plan has no changes
And when the project also has entity `owner` (`owner_id` bigint primary key) holding (7), and child has a column owner_id bigint (7 in its row) with a second native foreign key fk_child_owner [owner_id] to owner [owner_id], following the same advice (fk_child_parent to test, apply --select child, then apply) returns 0 each time and a fresh plan has no changes; afterwards duckdb_constraints() lists exactly one FOREIGN KEY on main.child, referencing owner, and inserting into main.child a row whose owner_id is 99 fails as a foreign key violation
```
