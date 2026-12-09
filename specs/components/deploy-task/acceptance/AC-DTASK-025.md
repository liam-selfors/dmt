# AC-DTASK-025

Covers: R-DTASK-014
Kind: generated-test

The project: a minimal project "shop" with a duckdb file target (schema `main`) and one model file holding entity `customer` (`id` bigint primary key, `email` string, `name` string) and entity `note` (`id` bigint).

```gherkin
Given that project applied once, then entity note removed from the model file
When main(["plan", "--project-dir", dir, "--select", "customer"]) runs
Then it returns 0, stdout contains the line "Warning: drop_table changes are skipped when selecting", that line comes after the "-- dmt plan for shop" header and before the last line, and no line of stdout starts "Warning: " in a plan of the unchanged project
```
