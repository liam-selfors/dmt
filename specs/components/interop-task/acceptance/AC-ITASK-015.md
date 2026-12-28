# AC-ITASK-015

Covers: R-ITASK-010
Kind: generated-test

```gherkin
Given a project "shop" whose profile is a postgres output with dsn DMT_TEST_POSTGRES_DSN and a fresh schema s (the test is skipped when that variable is unset), holding the enum type s.order_status ('new', 'paid'), the table s.orders (id bigint PRIMARY KEY, status s.order_status NOT NULL DEFAULT 'new', note text, twice bigint GENERATED ALWAYS AS (id * 2) STORED, token uuid DEFAULT gen_random_uuid()), the index ux_orders_note UNIQUE on (lower(note)) WHERE note IS NOT NULL and the view s.open_orders
When main(["import", "warehouse", "--project-dir", dir, "--schema", s, "--out", "models"]) runs
Then it returns 0, stdout has "Imported 1 table(s)", and the lines of stderr that start with "warning: " are exactly, in this order:
  "warning: skipped column twice on <s>.orders: a generated column can't be modelled yet"
  "warning: skipped index ux_orders_note on <s>.orders: an expression or partial index can't be modelled yet"
  "warning: skipped view <s>.open_orders: dmt doesn't model views"
And the written orders model has the columns id, status, note and token only, status with type string, accepted_values [new, paid] and default "'new'", and token with default {sql: "gen_random_uuid()"}
When the same command runs again
Then it returns 1, since the files exist, and stderr still has the three lines
```
