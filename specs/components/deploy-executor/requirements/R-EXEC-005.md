# R-EXEC-005

**R-EXEC-005** — On success, and on a `partial` result (R-EXEC-009), the audit row MUST be updated to that status with `finished_at`, `steps_total`, `steps_succeeded`, `dmt_version` and `manifest_json` = the `json.dumps` of `manifest-types` `manifest_to_dict(manifest)`; on error to status `error` with `manifest_json` null. In both cases `steps_total` is the number of plan steps and `steps_succeeded` the number whose final status is `success` (steps rolled back with the transaction do not count). The lock row MUST then be deleted in every case.
