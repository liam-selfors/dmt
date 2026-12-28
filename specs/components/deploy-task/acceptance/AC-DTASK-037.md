# AC-DTASK-037

Covers: R-DTASK-004
Kind: generated-test

The project: a minimal project "shop" with a duckdb file target (schema `main`) and one model file holding entity `customer` (`id` bigint primary key, `email` string, nullable, no description), applied once with `main(["apply", "--project-dir", dir])`. After each `main(["plan", "--project-dir", dir])` below, the summary is the last line of stdout that starts "Plan: ".

```gherkin
Given that project, applied
When email is made not nullable and plan runs
Then the summary is exactly "Plan: 0 to add, 1 safe, 0 destructive (1 can be refused by existing rows)", and in target/plan.json the one step has can_be_refused true and classification "safe"
When email is made nullable again, customer gets the description "People", and plan runs
Then the summary is exactly "Plan: 0 to add, 1 safe, 0 destructive", and the one step has can_be_refused false
```
