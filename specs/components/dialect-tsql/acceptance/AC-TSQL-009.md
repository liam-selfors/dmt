# AC-TSQL-009

Covers: R-TSQL-008
Kind: generated-test

```gherkin
Given each variant and a node with every column type that variant supports, keys, a foreign key, an identity column, defaults, descriptions, a grant and valid physical options
When every DDL renderer the capabilities allow is called
Then each statement parses with sqlglot read="tsql" without raising, except synapse and fabric CREATE TABLE statements containing NOT ENFORCED
```
