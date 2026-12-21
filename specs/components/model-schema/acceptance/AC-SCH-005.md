# AC-SCH-005

Covers: R-SCH-001
Kind: generated-test

```gherkin
Given a document {"version": 1, "entities": [{"name": "c", "columns": [{"name": "s", "type": "string", "accepted_values": ["a", 1, 2.5, true, null]}]}], "domains": [{"name": "d", "type": "string", "accepted_values": ["a"]}], "sources": [{"name": "erp", "schema": "raw-data 2024"}]}
When validate is called
Then it returns an empty list
When the column's accepted_values is ["a", ["b"]], and in another document the domain's is ["a", {"b": 1}]
Then the first reports an issue at "/entities/0/columns/0/accepted_values/1" and the second one at "/domains/0/accepted_values/1"
```
