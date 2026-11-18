# AC-SEL-005

Covers: R-SEL-005
Kind: generated-test

```gherkin
Given any manifest
When select is called with previous None and each of ["colour:red"], ["tag:"], ["state:changed"], ["resource_type:view"], ["++a"], ["a++"], ["@+a"], and ["state:modified"], and with ["tag:x", "state:changed"]
Then every call except the ["state:modified"] one raises SelectorError whose message names its malformed atom (the last names "state:changed", not --state), and ["state:modified"] raises SelectorError "state selection requires --state"
```
