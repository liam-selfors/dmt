# AC-SCH-004

Covers: R-SCH-004
Kind: generated-test

```gherkin
Given documents with version 2; with an entity missing name; with a foreign key on_delete "explode"; with an entity named "9x"; with a column references "ref(customer)"; and with a column references "source(\"erp\", \"regions\")"
When validate is called on each
Then the first five report "version must be 1", "missing required key name", a message starting "must be one of" and containing "cascade",
  "invalid name 9x" and "invalid reference ref(customer)"; the last reports no issues
```
