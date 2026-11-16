# AC-INIT-003

Covers: R-INIT-002
Kind: generated-test

```gherkin
Given scaffold("shop", dir, "snowflake")
When profiles.yml is read
Then it contains "type: snowflake", a commented "account" line and "env_var('DMT_PASSWORD')"
```
