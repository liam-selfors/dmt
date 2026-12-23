# AC-PG-014

Covers: R-PG-008
Kind: generated-test

```gherkin
Given dialect()
When normalize_default is called with each text on the left
Then it returns the text on the right:
  "((0))" -> "0"
  "('x'::text)::character varying" -> "'x'"
  "((1 + 2) * (3 + 4))" -> "(1 + 2) * (3 + 4)"
  "(1 + 2) * (3 + 4)" -> "(1 + 2) * (3 + 4)"
  "('a)' || 'b')" -> "'a)' || 'b'"
  "('(a' || 'b')" -> "'(a' || 'b'"
  "(1" -> "(1"
  "nextval('s'::regclass)" -> "nextval('s'::regclass)"
  "'5'::text" -> "'5'"
  "(now())" -> "current_timestamp"
  "CURRENT_DATE" -> "current_date"
And normalize_default(None) returns None
```
