# R-PLAN-018

**R-PLAN-018** — `plan` MUST first replace `manifest` and `dialect` with what `dialect-core` `align_names(manifest, catalog, dialect)` returns, and use those for diffing, rendering, step descriptions and relation keys; a `ValueError` from it MUST become a `PlanError` with its message. Where `plan` matches desired tables to catalog tables by relation key case-insensitively, an exact-spelling match MUST win over a case-insensitive one. A plan whose catalog has no name the platform would fold differently is therefore unchanged (liam-selfors/dmt#81).
