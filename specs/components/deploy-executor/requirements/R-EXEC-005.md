# R-EXEC-005

**R-EXEC-005** — On success the audit row MUST be updated to status `success` with `finished_at`, `steps_total`, `steps_succeeded`, `dmt_version` and `manifest_json` = the `json.dumps` of `manifest-types` `manifest_to_dict(manifest)`; on error to status `error` with `manifest_json` null. The lock row MUST then be deleted in every case.
