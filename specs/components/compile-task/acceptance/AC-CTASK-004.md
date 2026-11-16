# AC-CTASK-004

Covers: R-CTASK-004
Kind: generated-test

```gherkin
Given diagnostics [warning W1 at a.yml:3, error E2 at b.yml:1, error E1 at a.yml:2]
When print_diagnostics writes them to a buffer
Then the lines are the two errors in given order, then the warning, then "2 error(s), 1 warning(s)"
```
