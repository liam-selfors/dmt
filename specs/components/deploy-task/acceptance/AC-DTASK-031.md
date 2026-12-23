# AC-DTASK-031

Covers: R-DTASK-016
Kind: generated-test

The project: a minimal project "shop" with a duckdb file target (schema `main`) and one model file models/shop.yml holding entity `parent` (`parent_id` bigint primary key), entity `child` (`child_id` bigint primary key, `parent_id` bigint, foreign key fk_child_parent [parent_id] to parent [parent_id] with enforcement native), entity `grand` (`grand_id` bigint primary key, `child_id` bigint, foreign key fk_grand_child [child_id] to child [child_id] with enforcement native) and entity `node` (`node_id` bigint primary key, `up_id` bigint, foreign key fk_node_up [up_id] to node [node_id] with enforcement native).

```gherkin
Given that project applied once, with rows (1) in main.parent, (10, 1) in main.child, (100, 10) in main.grand, and (1, NULL) then (2, 1) in main.node
When fk_child_parent's enforcement is set to test and main(["plan", "--project-dir", dir]) runs
Then it returns 2 with exactly one E502 refusal, relation_key "main.child", whose message starts "Cannot change main.child: the foreign key fk_grand_child of main.grand depends on it" and contains "run dmt apply --select grand to rebuild main.grand without it"
And following that advice, with fk_grand_child's enforcement set to test as well, main(["apply", "--project-dir", dir, "--select", "grand"]) returns 0, and then main(["apply", "--project-dir", dir]) returns 0; every table keeps its rows; duckdb_constraints() lists a FOREIGN KEY on no table but node; and a fresh plan has no changes
And with the column label (string(40), not nullable, default "'x'") added to node instead, plan returns 0 with no refusal, and apply returns 0 with node's rows kept and label 'x'
And with entities `a` and `b` added, whose native foreign keys reference each other, plan returns 1 and stderr contains "foreign key cycle cannot be declared on duckdb", so such a pair never reaches the database
```
