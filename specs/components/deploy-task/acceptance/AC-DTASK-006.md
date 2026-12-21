# AC-DTASK-006

Covers: R-DTASK-005
Kind: generated-test

```gherkin
Given that applied project, a plan saved by main(["plan", ...]), and then a new column added to the model
When main(["apply", "--project-dir", dir, "--plan", "target/plan.json"]) runs
Then it returns 2, prints "plan is stale: re-run dmt plan", and run_results.json has command apply, status refused and no results
```
