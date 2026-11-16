# AC-SEL-005

Covers: R-SEL-005
Kind: generated-test

```gherkin
Given any manifest
When select is called with ["colour:red"], ["tag:"], ["state:changed"], ["resource_type:view"], ["++a"], ["a++"], ["@+a"], and ["state:modified"] with previous None
Then each raises SelectorError naming the atom, and the last message is "state selection requires --state"
```
