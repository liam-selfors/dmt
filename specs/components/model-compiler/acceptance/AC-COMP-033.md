# AC-COMP-033

Covers: R-COMP-015
Kind: generated-test

```gherkin
Given an entity t with the columns email (string), k (string(5)) and status (string), and the checks c1 "(email ~ '^[a-z]+$'::text)", c2 "((k)::text = ANY ((ARRAY['a'::character varying, 'b'::character varying])::text[]))", c3 "(status <> 'new'::shop.order_status)" and c4 "k IN ('a', 'b')"
When compile_documents runs for a target of type postgres
Then there are no diagnostics, and each check's expression in the manifest is the text as written
When c5 "(emial ~ '^a'::text)" and c6 "k ~ ((" are added and compile_documents runs for the same target
Then there are exactly two diagnostics, E211 naming emial and E216 naming c6
When compile_documents runs for a target of type duckdb with only c4
Then there are no diagnostics
```
