# AC-DIFF-010

Covers: R-DIFF-010
Kind: generated-test

```gherkin
Given a dialect with grants true, desired grants select to [analyst, auditor], previous grants select to [analyst, intern], and a new entity with grants select to [analyst]
When diff is called
Then the existing entity gives grant select auditor and revoke select intern, and the new entity gives create_table and grant select analyst
```
