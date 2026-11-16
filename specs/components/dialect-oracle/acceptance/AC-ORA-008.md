# AC-ORA-008

Covers: R-ORA-007
Kind: generated-test

```gherkin
Given a node with every supported column type, keys, a foreign key with on_delete cascade, an identity column, defaults, descriptions, a grant and every physical option
When every DDL renderer is called
Then each returned statement parses with sqlglot read="oracle" without raising
```
