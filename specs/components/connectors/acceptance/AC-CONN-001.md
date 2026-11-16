# AC-CONN-001

Covers: R-CONN-001
Kind: generated-test

```gherkin
Given a duckdb TargetConfig (type duckdb, schema main, credentials {"path": ":memory:"}) and a postgres TargetConfig with credentials {"dsn": VAR-DMT-TEST-POSTGRES-DSN} (skipped when unset)
When connect is called for each and query("SELECT 1 AS One") runs
Then both return [{"one": 1}]; a snowflake target with credentials {"user": "u"} raises ConnectionFailed naming "account"; and a snowflake target with all keys while snowflake.connector cannot be imported raises ConnectionFailed "install snowflake-connector-python to use the snowflake adapter"
```
