# AC-TSQL-001

Covers: R-TSQL-001
Kind: generated-test

```gherkin
Given dialect(), dialect("synapse"), dialect("fabric") and dialect("azuresql")
When resolve_enforcement runs on a node with primary key, unique key, foreign key and check (all auto) for each of the first three
Then the modes are native ×4 for sqlserver; informational, informational, test, test for synapse; informational ×3 and test for fabric; and "azuresql" raises ValueError naming sqlserver, synapse and fabric
```
