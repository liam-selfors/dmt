# AC-EXEC-001

Covers: R-EXEC-001
Kind: generated-test

```gherkin
Given a plan with steps 1 (additive) and 2 (destructive, description "drop table core.old") and a connection that records statements
When apply is called without allow_destructive
Then it raises PolicyRefused whose message contains "[2] drop table core.old", and the connection received no statement

Given a plan whose steps 1 to 3 are destructive steps of entity.shop.t described "rebuild core.t: x" and step 4 a destructive step of entity.shop.u described "drop column core.u.c"
When apply is called without allow_destructive
Then the PolicyRefused message contains "[1-3] rebuild core.t: x" and "[4] drop column core.u.c", and contains "rebuild core.t: x" exactly once
```
