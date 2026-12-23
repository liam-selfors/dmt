# AC-DIFF-028

Covers: R-DIFF-005
Kind: generated-test

```gherkin
Given the postgres dialect and catalog table core.t with columns a (uuid, default "gen_random_uuid()"), b (integer, default "(1 + 1)"), c (string, default "lower('X'::text)") and d (boolean, default "true")
And desired columns a with default "GEN_RANDOM_UUID ( )" and default_sql true, b with default "1+1" and default_sql true, c with default "lower('X')" and default_sql true, and d with default "true" and default_sql true
When diff is called
Then there is exactly one alter_column_default, for c, with detail {"from": "lower('X'::text)", "to": "lower('X')", "sql": true}
```
