# dbt Exporter — Non-Functional Constraints

- **Third-party imports:** `PyYAML` (`safe_dump`, `sort_keys=False`).
- **Compatible with dbt Core 1.8 and later** (`data_tests` key, model
  contracts with `constraints`).
- **Pure.** `export` returns text; the caller writes files.
