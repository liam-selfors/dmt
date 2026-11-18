# Driver calls

`T` is the target's `connect_timeout` (or `None`). "Present" keyword
arguments omit every key whose value is `None`. `<db>` is the target's
`database`.

| Adapter | Call |
| --- | --- |
| duckdb | `duckdb.connect(database=<path or ":memory:">, read_only=<bool(read_only)>)`, then per extension in order `execute("INSTALL <ext>")`, `execute("LOAD <ext>")` |
| postgres | with `dsn`: `psycopg.connect(<dsn>, application_name="dmt", connect_timeout=T, autocommit=True)`; else present `host, port (5432), user, password, dbname=<db>, sslmode, application_name="dmt", connect_timeout=T, autocommit=True` |
| redshift | `iam`: present `iam=True, cluster_identifier, db_user, region, profile, database=<db>, timeout=T`; else present `host, port (5439), user, password, database=<db>, timeout=T` |
| snowflake | present `account, user, password, private_key_file=<private_key_path>, private_key_file_pwd=<private_key_passphrase>, authenticator, role, warehouse, database=<db>, login_timeout=T, autocommit=True, session_parameters={"QUERY_TAG": "dmt"}` |
| bigquery | `oauth`: `Client(project=, location=)`; `service-account`: `Client.from_service_account_json(<keyfile>, project=, location=)`; `service-account-json`: `Client.from_service_account_info(<keyfile_json>, project=, location=)` |
| databricks | present `server_hostname=<host>, http_path, access_token=<token>, client_id, client_secret, catalog=<db>` |
| sqlserver, synapse, fabric | `pyodbc.connect(<conn>, timeout=T)`; `<conn>` joins with `;`: `DRIVER={<driver>}`, `SERVER=<server>,<port>`, `DATABASE=<db>`, `Encrypt=yes/no`, `TrustServerCertificate=yes/no`, then `UID=<user>`, `PWD=<password>` without `authentication`, else `Authentication=<authentication>` followed, for `ActiveDirectoryServicePrincipal` only, by `UID=<client_id>`, `PWD=<client_secret>` |
| oracle | `oracledb.connect(user=, password=, dsn=<dsn or "<host>:<port>/<service_name>">, tcp_connect_timeout=T)` |

**Transactions.** For postgres, redshift, databricks, pyodbc and oracle
connections, `raw.autocommit = True` is set right after connecting;
`begin` sets it `False`; `commit`/`rollback` call the raw method and then
set it `True`. Snowflake does the same through the method
`raw.autocommit(False)` / `raw.autocommit(True)`. DuckDB `begin` calls
`raw.begin()` and `commit`/`rollback` the raw methods only; DuckDB
statements MUST run on the raw connection itself (`raw.execute`, then
`raw.description`/`raw.fetchall()`), never on `raw.cursor()`, which in
DuckDB is a separate connection outside the open transaction. BigQuery:
all three are no-ops.

**Timing.** `duration_ms` is `int((time.monotonic() after − time.monotonic() before) × 1000)`.
