# AC-DBX-007

Covers: R-DBX-006
Kind: generated-test

```gherkin
Given a node with every supported column type, keys, a foreign key, a check, an identity column, defaults, descriptions, grants and physical options
When every DDL renderer the capabilities allow is called
Then each returned statement parses with sqlglot read="databricks" without raising
```
