# AC-DCORE-030

Covers: R-DCORE-020
Kind: generated-test

The defaults below are written between backticks, a backslash standing for itself.

```gherkin
Given rows for table shop.t with the varchar columns a, b, c, d and e, whose column_default are `('a\b'::text || 'c'::text)`, `'a\b'::text`, `('a' || 'b')`, `('one` followed by a line break and `two' || 'c')`, and null
When BaseDialect().build_catalog(rows) runs
Then shop.t's meta.unmodelled is exactly [{"kind": "default", "name": "a", "reason": "its SQL has a string with a backslash or a line break"}, {"kind": "default", "name": "d", "reason": "its SQL has a string with a backslash or a line break"}]
```
