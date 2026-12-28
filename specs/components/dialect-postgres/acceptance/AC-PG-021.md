# AC-PG-021

Covers: R-PG-008
Kind: generated-test

```gherkin
Given dialect()
When normalize_default is called with each text on the left
Then it returns the text on the right:
  "'new'::shop.order_status" -> "'new'"
  "'x'::shop.\"Mood\"" -> "'x'"
  "'x'::\"Mood\"" -> "'x'"
  "'x'::\"My Schema\".\"Odd.Name\"" -> "'x'"
  "'{ok}'::shop.mood[]" -> "'{ok}'"
  "'{}'::text[]" -> "'{}'"
  "'it''s'::shop.mood" -> "'it''s'"
  "'a::b.c'" -> "'a::b.c'"
  "nextval('shop.t_id_seq'::regclass)" -> "nextval('shop.t_id_seq'::regclass)"
```
