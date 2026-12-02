# R-FIX-009

**R-FIX-009** — A fixture that cannot run MUST have status `error`, outcome `null` and one of these messages, the run going on with the next fixture: when `connection.adapter_type` is `bigquery` or `databricks` (no transaction dmt can roll back), `fixtures need a transaction to roll back, which dmt does not use on <adapter>`, without calling `begin` or running any statement; when a setup row is rejected, `setup fixture <name> was rejected: <error>`; on any other exception, `str()` of it.
