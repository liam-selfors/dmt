# AC-APIC-009

Covers: R-APIC-009
Kind: generated-test

```gherkin
Given the shop manifest with, added to product, photo binary, meta_data json, seen_at timestamp_tz (with a unique key by itself) and a column named _hidden string(5)
When compile_api is called with a public product list, one at a time with columns ["slug", "photo"], columns ["slug", "meta_data"] and filters ["meta_data"], columns ["slug", "_hidden"], and columns ["slug", "seen_at"] with key "seen_at" and the operation get; and with a shape field of type "array<integer>"
Then each gives an E404 naming photo, meta_data, _hidden, seen_at and the field, and columns ["slug", "meta_data"] without the filter gives none
```
