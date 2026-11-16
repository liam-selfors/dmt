# AC-PLAN-004

Covers: R-PLAN-004
Kind: generated-test

```gherkin
Given the dialect-core BaseDialect, an empty catalog and entities a and b referencing each other; and the same with a BaseDialect subclass named "lite" whose capabilities set alter_add.foreign_key false
When plan is called
Then the first plan creates a and b without foreign key items and adds both foreign keys in the add_constraint phase; the second plan raises PlanError mentioning "foreign key cycle" and "enforcement: test"
```
