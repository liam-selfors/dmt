# AC-SCH-003

Covers: R-SCH-003
Kind: generated-test

```gherkin
Given a document whose entity has columns [{"name": "a"}, {"name": "b", "type": "int", "domain": "d"}] and a second entity with columns []
When validate is called
Then the issues include "exactly one of type or domain is required" at "/entities/0/columns/0" and "/entities/0/columns/1", and "columns must not be empty" at "/entities/1/columns"
```
