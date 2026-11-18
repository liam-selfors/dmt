# AC-CONN-008

Covers: R-CONN-008
Kind: generated-test

Each driver module is a fake in `sys.modules` whose `connect` (or BigQuery `Client` and its two class methods) records its positional and keyword arguments and returns a recording raw connection. `connect_timeout` is 9 unless stated; `database` is `db1`.

```gherkin
Given postgres credentials {"host": "h", "user": "u", "password": "p"}
When connect(target) is called
Then psycopg.connect receives kwargs {"host": "h", "port": 5432, "user": "u", "password": "p", "dbname": "db1", "application_name": "dmt", "connect_timeout": 9, "autocommit": True}

Given redshift credentials {"iam": true, "cluster_identifier": "c", "db_user": "d", "region": "r"}
When connect(target) is called
Then redshift_connector.connect receives {"iam": True, "cluster_identifier": "c", "db_user": "d", "region": "r", "database": "db1", "timeout": 9}, and the raw connection's autocommit is True

Given snowflake credentials {"account": "a", "user": "u", "private_key_path": "/k.p8", "role": "R"}
When connect(target) is called
Then snowflake.connector.connect receives {"account": "a", "user": "u", "private_key_file": "/k.p8", "role": "R", "database": "db1", "login_timeout": 9, "autocommit": True, "session_parameters": {"QUERY_TAG": "dmt"}}

Given databricks credentials {"host": "x.cloud", "http_path": "/sql", "client_id": "i", "client_secret": "s"}
When connect(target) is called
Then databricks.sql.connect receives {"server_hostname": "x.cloud", "http_path": "/sql", "client_id": "i", "client_secret": "s", "catalog": "db1"}

Given oracle credentials {"user": "u", "password": "p", "host": "o", "service_name": "S"}
When connect(target) is called
Then oracledb.connect receives {"user": "u", "password": "p", "dsn": "o:1521/S", "tcp_connect_timeout": 9}

Given bigquery credentials {"project": "P", "location": "EU", "method": "service-account", "keyfile": "/k.json"}, then {"project": "P", "method": "service-account-json", "keyfile_json": {"k": 1}}, then {"project": "P"}
When connect(target) is called
Then Client.from_service_account_json receives ("/k.json",) with {"project": "P", "location": "EU"}, Client.from_service_account_info receives ({"k": 1},) with {"project": "P", "location": None}, and Client receives {"project": "P", "location": None}
```
