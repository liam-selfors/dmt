# R-FEXP-002

**R-FEXP-002** — `export` MUST raise `ExportError` for a manifest whose `api` is `None`, with message `the project has no api section`, and for an `adapter_type` not in `SUPPORTED`, with message `a FastAPI app can be exported for duckdb and postgres targets, not <adapter_type>`.
