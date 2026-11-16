# AC-INIT-001

Covers: R-INIT-001
Kind: generated-test

```gherkin
Given an empty temp working directory
When main runs ["init"], ["init", "9bad"], ["init", "shop", "--adapter", "mysql"], ["init", "shop", "--colour"] and ["init", "shop", "--dir"]
Then each returns 3 with usage on stderr
```
