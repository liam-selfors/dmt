# R-DBTI-001

**R-DBTI-001** — `read_dbt_manifest` MUST read dbt's `manifest.json` and return a `DbtLineage` with every `sources` entry and every `nodes` entry of resource type `model`, as `interface/data/DbtLineage.md` states, each list sorted by unique id; `project_name` from `metadata.project_name` (or `null`).
