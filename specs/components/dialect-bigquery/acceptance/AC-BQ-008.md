# AC-BQ-008

Covers: R-BQ-007
Kind: generated-test

```gherkin
Given a node with every column type of the mapping, a primary key, a foreign key, defaults, descriptions, grants and every physical option
When every DDL renderer the capabilities allow is called
Then each returned statement parses with sqlglot read="bigquery" without raising
```
