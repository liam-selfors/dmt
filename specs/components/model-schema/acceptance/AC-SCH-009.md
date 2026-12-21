# AC-SCH-009

Covers: R-SCH-004
Kind: generated-test

```gherkin
Given documents that are valid except for, one at a time: an entity's unique_keys item with columns []; a foreign key with columns []; an index with columns []; a template with columns []; an extra key "colour" on a unique key, a foreign key, a check, an index, a grant, a domain, a template, a source and a source table; and a foreign key without columns
When validate is called on each
Then each gives at least one issue, whose pointer is at or under the changed item; the extra keys give "unknown key colour" and the last "missing required key columns"
```
