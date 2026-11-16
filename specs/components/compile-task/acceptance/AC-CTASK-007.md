# AC-CTASK-007

Covers: R-CTASK-007
Kind: generated-test

```gherkin
Given that two-entity project
When main(["ls", "--project-dir", dir, "-s", "+orders"]), with "--output", "json", and with "--select", "colour:red" run
Then the first prints "customer" and "orders" lines, the second a JSON array of two objects with unique_id, name, schema, resource_type and path, and the third returns 3
```
