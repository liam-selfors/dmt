# AC-CONN-011

Covers: R-CONN-009
Kind: generated-test

Fakes as in AC-CONN-008 (the recording raw connection also records the SQL of every `execute` on it or on its cursors, in order, and keeps attributes set on it); `database` is `db1`, no `connect_timeout`.

```gherkin
Given postgres credentials {"host": "h", "lock_timeout": 5, "statement_timeout": 1.5}
When connect(target) is called
Then the statements executed are exactly "SET lock_timeout = 5000" then "SET statement_timeout = 1500"

Given snowflake credentials {"account": "a", "user": "u", "password": "p", "lock_timeout": 2.5, "statement_timeout": 60}
When connect(target) is called
Then snowflake.connector.connect receives session_parameters {"QUERY_TAG": "dmt", "LOCK_TIMEOUT": 3, "STATEMENT_TIMEOUT_IN_SECONDS": 60}

Given sqlserver credentials {"server": "s", "user": "u", "password": "p", "lock_timeout": 1, "statement_timeout": 30.2}
When connect(target) is called
Then the statements executed are exactly "SET LOCK_TIMEOUT 1000" and the raw connection's timeout is 31

Given oracle credentials {"user": "u", "password": "p", "dsn": "d", "lock_timeout": 10, "statement_timeout": 4}
When connect(target) is called
Then the statements executed are exactly "ALTER SESSION SET DDL_LOCK_TIMEOUT = 10" and the raw connection's call_timeout is 4000

Given redshift credentials {"host": "h", "user": "u", "password": "p", "lock_timeout": 5, "statement_timeout": 7} and dmt-logging capturing events
When connect(target) is called
Then the statements executed are exactly "SET statement_timeout TO 7000" and a warning event connect.timeout_unsupported has message "lock_timeout is not supported on redshift; ignored"

Given postgres credentials {"host": "h", "lock_timeout": 0}, then {"host": "h", "statement_timeout": "5"}, then {"host": "h", "lock_timeout": true}
When connect(target) is called for each
Then each raises ConnectionFailed, the messages being "lock_timeout must be a positive number of seconds", "statement_timeout must be a positive number of seconds" and "lock_timeout must be a positive number of seconds", and psycopg.connect is never called

Given a duckdb target with credentials {"path": ":memory:", "statement_timeout": 3} and the real duckdb module
When connect(target) is called and query("SELECT 1 AS one") runs
Then it returns [{"one": 1}] and a warning event connect.timeout_unsupported has message "statement_timeout is not supported on duckdb; ignored"
```
