# AC-LINT-005

Covers: R-LINT-004
Kind: generated-test

```gherkin
Given entity wide with 4 columns, primary key [id], description, and a foreign key on [a, b] where the entity has an index on [a, b, c]; config {"rules": {"max-columns": {"max": 3}, "require-description": {"columns": true}}}
When lint is called
Then there is a max-columns finding for wide, require-description findings for each of the 4 columns (none described), and no fk-index finding
```
