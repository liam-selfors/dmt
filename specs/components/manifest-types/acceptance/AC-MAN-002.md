# AC-MAN-002

Covers: R-MAN-002
Kind: generated-test

```gherkin
Given dicts with metadata.dmt_schema_version 2, with no metadata, and with a node missing "columns"
When manifest_from_dict is called on each
Then each raises ManifestFormatError, the first message contains "2"; and a valid dict whose node
  has an extra key "future_field" loads without error
```
