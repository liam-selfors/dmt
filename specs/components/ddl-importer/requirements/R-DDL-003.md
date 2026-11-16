# R-DDL-003

**R-DDL-003** — Unnamed constraints MUST get dmt's default names (`pk_<t>`, `uq_<t>_<cols>`, `fk_<t>_<target>`, `ck_<t>_<n>`), and foreign keys MUST set `ref_unique_id` to `table.<target relation key>` and lower-cased actions.
