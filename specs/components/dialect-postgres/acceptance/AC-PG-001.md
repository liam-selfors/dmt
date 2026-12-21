# AC-PG-001

Covers: R-PG-001
Kind: generated-test

```gherkin
Given dialect() and dialect("x")
When the result is inspected
Then the first has name "postgres", capabilities.dialect "postgres" and capabilities.modes.foreign_key ["native"] and capabilities.not_valid true; the second raises ValueError
```
