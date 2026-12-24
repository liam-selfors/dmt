# AC-DTASK-032

Covers: R-DTASK-017
Kind: generated-test

```gherkin
Given a minimal project "shop" with a postgres profile pointing at VAR-DMT-TEST-POSTGRES-DSN (skipped when unset) and a unique schema, and entity t with columns id bigint primary key, c string with default {sql: "lower('X')"} and u uuid with default {sql: "gen_random_uuid()"}
When main(["apply", ...]) runs
Then it returns 1, stdout contains "Apply did not converge" and exactly one line "    write in the model: default: {sql: \"lower('X'::text)\"}", and nothing about u
When the model's default for c is replaced by the text after "write in the model: " from that line, and main(["plan", "--detailed-exitcode", ...]) runs
Then it returns 0 and prints "No changes."
```
