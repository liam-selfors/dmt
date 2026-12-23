# AC-DTASK-002

Covers: R-DTASK-002
Kind: generated-test

```gherkin
Given a minimal project "shop" with a postgres profile (host 127.0.0.1, port 1, user u, password "s3cr3t-Value-91", dbname d, connect_retries 0) and dmt-logging json output
When main(["debug", "--project-dir", dir, "--log-format", "json"]) runs with stdout and stderr captured
Then it returns 4, stdout contains "Connection test: FAILED" and "password: ***" and "user: u", and neither stream contains "s3cr3t-Value-91"; with the credential dsn "host=127.0.0.1 port=1 dbname=d password=s3cr3t-Value-91" also in that profile it prints "dsn: ***" and neither stream contains "s3cr3t-Value-91"; with a duckdb profile it returns 0, prints "Connection test: OK", and stdout's lines from its second on are, in order, "project: shop", "project directory: <the project directory>", "profiles directory: <the profiles directory>", "profile: shop", "target: <its target name>" and "  type: duckdb"
```
