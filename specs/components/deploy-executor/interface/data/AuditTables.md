# Audit tables

`audit_nodes` returns these two `manifest-types` `Node`s (resource type
`table`, unique ids `table.<audit_schema>.<name>`):

`dmt_audit`: `invocation_id` string(36) not null (primary key
`pk_dmt_audit`), `project_name` string(256), `target_name` string(256),
`status` string(16) (`running`, `success`, `partial`, `error`), `started_at`
timestamp_tz, `finished_at` timestamp_tz, `dmt_version` string(32),
`steps_total` integer, `steps_succeeded` integer, `manifest_json`
string.

`dmt_deploy_lock`: `lock_name` string(512) not null, `invocation_id`
string(36) not null, `holder` string(256), `acquired_at` timestamp_tz
not null. No keys (the protocol below does not rely on any).

Lock name: `<project_name>/<target_name>`. Holder: `<user>@<host>`
from `getpass.getuser()` and `socket.gethostname()`.
