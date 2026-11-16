# AC-LINT-002

Covers: R-LINT-002
Kind: generated-test

```gherkin
Given entities b and a each violating require-primary-key and naming-convention on column "BadCol"
When lint is called
Then findings are ordered: a/None/require-primary-key, a/BadCol/naming-convention, b/None/require-primary-key, b/BadCol/naming-convention
```
