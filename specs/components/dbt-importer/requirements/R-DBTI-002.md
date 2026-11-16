# R-DBTI-002

**R-DBTI-002** — `read_dbt_manifest` MUST raise `DbtImportError` naming the path for a missing file, invalid JSON, or a `metadata.dbt_schema_version` URL whose trailing `vN.json` has N below 10.
