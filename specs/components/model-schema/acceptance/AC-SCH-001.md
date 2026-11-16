# AC-SCH-001

Covers: R-SCH-001
Kind: generated-test

```gherkin
Given json_schema()
When it is checked with jsonschema.Draft202012Validator.check_schema, and validate is called on the document
  {"version": 1, "entities": [{"name": "c", "columns": [{"name": "id", "type": "bigint"}], "physical": {"snowflake": {"anything": 1}}, "meta": {"k": [1]}}]}
Then check_schema raises nothing, the schema has the stated $schema and $id, and validate returns an empty list
```
