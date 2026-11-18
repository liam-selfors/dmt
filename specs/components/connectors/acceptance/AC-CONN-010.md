# AC-CONN-010

Covers: R-CONN-008
Kind: generated-test

Fake `psycopg` and `snowflake.connector` modules as in AC-CONN-008; each raw connection records every assignment to `autocommit` (postgres) or call of `autocommit(flag)` (snowflake), and calls of `commit`/`rollback`.

```gherkin
Given a postgres connection from credentials {"dsn": "postgresql://x"}
When begin, commit, begin, rollback are called
Then psycopg.connect received ("postgresql://x",) with {"application_name": "dmt", "connect_timeout": None, "autocommit": True}, and the recorded autocommit values after connecting are [True, False, True, False, True] with commit then rollback called once each

Given a snowflake connection with credentials {"account": "a", "user": "u", "password": "p"}
When begin then commit are called
Then autocommit(False) then autocommit(True) were called

Given a duckdb connection, dmt-logging configured json at level debug to a buffer, and time.monotonic patched to return 10.0 then 10.25 for the statement
When query("SELECT 1") runs
Then the sql.run event has duration_ms 250
```
