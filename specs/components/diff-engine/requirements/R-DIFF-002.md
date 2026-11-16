# R-DIFF-002

**R-DIFF-002** — A catalog node whose relation key is the relation key of an entity of `previous` and that matches no entity of `manifest` (directly or as a rename source) MUST produce `drop_table`. Every other unmatched catalog node MUST be listed, sorted, in `unmanaged` and never changed. Audit tables (glossary) MUST be ignored entirely.
