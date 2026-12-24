# AC-DIFF-028

Covers: R-DIFF-005
Kind: generated-test

```gherkin
Given Pg, a `dialect-core` BaseDialect subclass whose name is "postgres" (so expressions parse with sqlglot's postgres dialect), and catalog table core.t whose columns have, as default_printed (default being normalize_default of it): a uuid "gen_random_uuid()", b integer "(1 + 1)", c string "lower('X'::text)", d boolean "true", e date "('2020-01-01'::date + 1)", f numeric "(5 / 2)", g string "'a'::text"
And desired columns, each with default_sql true: a "GEN_RANDOM_UUID ( )", b "1+1", c "lower('X')", d "true", e "'2020-01-01'::date + 1", f "'5'::numeric / 2", g "'a'"
When diff is called with Pg
Then there are exactly three alter_column_default changes: for c with detail {"from": "lower('X'::text)", "to": "lower('X')", "sql": true}, for f with detail {"from": "(5 / 2)", "to": "'5'::numeric / 2", "sql": true}, and for g with detail {"from": "'a'::text", "to": "'a'", "sql": true}
And with the same catalog but default_printed None on every column, column e is compared with its default and still matches
```
