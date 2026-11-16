# AC-DBX-001

Covers: R-DBX-001
Kind: generated-test

```gherkin
Given dialect()
When resolve_enforcement runs on a node with primary key, unique key, foreign key and check, all auto
Then the modes are informational, test, informational, native; and inline.check is false
```
