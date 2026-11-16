# AC-EXEC-001

Covers: R-EXEC-001
Kind: generated-test

```gherkin
Given a plan with steps 1 (additive) and 2 (destructive, description "drop table core.old") and a connection that records statements
When apply is called without allow_destructive
Then it raises PolicyRefused whose message contains "[2] drop table core.old", and the connection received no statement
```
