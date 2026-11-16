# AC-RS-006

Covers: R-RS-006
Kind: generated-test

```gherkin
Given a node with every column type of the mapping, keys, a foreign key, an identity column, defaults, descriptions, a grant and every physical option
When every DDL renderer the capabilities allow is called
Then each returned statement parses with sqlglot read="redshift" without raising
```
