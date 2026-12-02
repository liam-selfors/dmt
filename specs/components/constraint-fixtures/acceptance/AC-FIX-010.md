# AC-FIX-010

Covers: R-FIX-009
Kind: generated-test

Database, `C`, `M`, modes and fixtures as in AC-FIX-003; `orphan_order` and `one_customer` are AC-FIX-003's.

```gherkin
Given that database
When run_fixtures runs the fixtures
Then bad_setup is error with outcome None and a message starting "setup fixture short_email was rejected: "

Given a connection object like C but with adapter_type "bigquery", recording calls
When run_fixtures runs one_customer
Then the result is error with outcome None and message "fixtures need a transaction to roll back, which dmt does not use on bigquery", and begin, execute and query were never called

Given a connection like C whose begin raises RuntimeError("boom") on its first call only
When run_fixtures runs orphan_order then one_customer
Then orphan_order is error with outcome None and message "boom", rollback was called for it, and one_customer is pass
```
