# AC-DTASK-033

Covers: R-DTASK-018
Kind: generated-test

```gherkin
Given a postgres target (DMT_TEST_POSTGRES_DSN, a fresh schema, quoting off) holding a table created as "Customer" with columns id bigint primary key and "Email" text, with rows (1, 'a') and (2, 'a')
And a model with entity Customer in that schema (id bigint primary key, Email string with a unique key whose enforcement is test)
When "dmt test" runs
Then it exits 1 with one FAIL line for the unique key on Email, and no ERROR line (the test reached "Customer" and its "Email" column)
```
