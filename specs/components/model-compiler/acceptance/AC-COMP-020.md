# AC-COMP-020

Covers: R-COMP-018
Kind: generated-test

```gherkin
Given a source table with columns [a int] and primary_key [zz], and a second source table with columns [a int] and unique_keys [{columns: [yy]}]
When compile_project runs
Then the diagnostics hold one E211 naming zz and one E211 naming yy, and no other error
Given a source table with no columns and primary_key [zz]
When compile_project runs
Then it is ok and the source node's primary key columns are ["zz"]
```
