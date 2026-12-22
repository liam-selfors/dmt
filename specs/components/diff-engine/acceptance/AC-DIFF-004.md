# AC-DIFF-004

Covers: R-DIFF-004
Kind: generated-test

```gherkin
Given a fake dialect subclassing dialect-core's BaseDialect (so it has every other method, accepted_value_checks included) and rendering types as upper case text, catalog column types string(20) (physical VARCHAR(20)) for a, decimal(10,2) for b, integer for c and "weird" (unparsable logical, physical WEIRD) for d, and desired a string(40), b decimal(8,2), c integer, d integer
When diff is called
Then a gives alter_column_type safe with change widening, b destructive narrowing, c nothing, d destructive incompatible
```
