# AC-DTASK-002

Covers: R-DTASK-002
Kind: generated-test

```gherkin
Given a minimal project "shop" with a postgres profile (host 127.0.0.1, port 1, user u, password "s3cr3t-Value-91", dbname d, connect_retries 0) and dmt-logging json output
When main(["debug", "--project-dir", dir, "--log-format", "json"]) runs with stdout and stderr captured
Then it returns 4, stdout contains "Connection test: FAILED" and "password: ***" and "user: u", and neither stream contains "s3cr3t-Value-91"; with a duckdb profile it returns 0 and prints "Connection test: OK"
```
