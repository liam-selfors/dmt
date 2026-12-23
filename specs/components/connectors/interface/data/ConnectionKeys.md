# Target connection keys

| Adapter | Driver module (pip package) | Keys (credentials of the target) |
| --- | --- | --- |
| duckdb | `duckdb` (duckdb) | `path` (default `:memory:`), `read_only` (bool), `extensions` (list, each `INSTALL`+`LOAD`ed) |
| postgres | `psycopg` (psycopg[binary]) | `dsn`, or `host`, `port` (5432), `user`, `password`, `dbname`, `sslmode`; `application_name` is set to `dmt` |
| redshift | `redshift_connector` (redshift_connector) | `host`, `port` (5439), `user`, `password`, `dbname`; or `iam: true` with `cluster_identifier`, `db_user`, `region`, `profile` |
| snowflake | `snowflake.connector` (snowflake-connector-python) | `account`, `user`, one of `password`, `private_key_path` (+ `private_key_passphrase`), `authenticator`; `role`, `warehouse`, `database`; session `QUERY_TAG` is `dmt` |
| bigquery | `google.cloud.bigquery` (google-cloud-bigquery) | `project`, `location`, `method` (`oauth` default, `service-account` with `keyfile`, `service-account-json` with `keyfile_json`), `job_timeout_seconds` |
| databricks | `databricks.sql` (databricks-sql-connector) | `host`, `http_path`, and `token`, or `client_id` + `client_secret` (OAuth machine-to-machine); `catalog` |
| sqlserver, synapse, fabric | `pyodbc` (pyodbc) | `server`, `port` (1433), `database`, `driver` (`ODBC Driver 18 for SQL Server`), `encrypt` (true), `trust_cert` (false), and `user` + `password`, or `authentication` (`ActiveDirectoryServicePrincipal` with `client_id` + `client_secret` + `tenant_id`, `ActiveDirectoryInteractive`, `ActiveDirectoryDefault`) |
| oracle | `oracledb` (oracledb) | `user`, `password`, and `dsn`, or `host`, `port` (1521), `service_name` |

Every adapter also accepts `connect_timeout` and `connect_retries`
(default 1), and the session timeouts `lock_timeout` and
`statement_timeout` (seconds; see `DriverCalls.md`).
