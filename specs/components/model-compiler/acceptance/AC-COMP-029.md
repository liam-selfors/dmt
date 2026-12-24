# AC-COMP-029

Covers: R-COMP-023
Kind: generated-test

```gherkin
Given entity t with columns whose defaults are mappings {sql: <text>}, the texts being, in turn (each shown between backticks, a backslash standing for itself): `gen_random_uuid()`, `'a;b' || $x$--$x$`, `E'it\'s;'`, `"semi;colon"`, `1; drop table t`, `now() -- x`, `now() /* x */`, `'a\'`, `'open`, the empty text, and `now()` followed by a line break and `+ 1`
When compile_documents runs
Then the first four compile, each with default_sql true and default exactly the text given
And the fifth to eleventh each give E215 whose message contains "has an unsafe raw default", with the reasons "; outside a string literal", "-- outside a string literal", "/* outside a string literal", "it can't be scanned", "it can't be scanned", "it is empty" and "it spans more than one line" respectively
```
