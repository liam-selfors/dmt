# AC-DTASK-019

Covers: R-DTASK-010
Kind: generated-test

The project: a minimal project "shop" with a duckdb file target (schema `main`) and one model file holding entity `customer` (`id` bigint primary key, `email` string, `name` string).

```gherkin
Given that project
When main(["apply", "--project-dir", dir]) runs
Then it returns 0, prints "Converged: a fresh plan has no changes.", and run_results.json has status success

Given a fresh copy of that project whose dmt_project.yml also has on-apply-end ["ALTER TABLE main.customer ADD COLUMN extra INTEGER"]
When main(["apply", "--project-dir", dir]) runs
Then it returns 1, stdout contains "Apply did not converge: a fresh plan still has 1 change(s):" followed by one group line starting "  [1" ("  [1] " or "  [1-2] ", as many statements as the dialect renders for the drop) that contains "extra", run_results.json has status not_converged, and the dmt_audit table's latest row has status success

Given another fresh copy with the same on-apply-end
When main(["apply", "--project-dir", dir, "--skip-convergence-check"]) runs
Then it returns 0 and stdout contains neither "Converged" nor "did not converge"

Given a fresh copy of that project with a second entity orders (id bigint primary key) in the same model file
When main(["apply", "--project-dir", dir, "--select", "customer"]) runs
Then it returns 0, prints "Converged: a fresh plan for the selected entities has no changes.", and doesn't print "Converged: a fresh plan has no changes."
```
