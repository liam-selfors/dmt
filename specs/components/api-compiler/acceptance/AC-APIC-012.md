# AC-APIC-012

Covers: R-APIC-012
Kind: generated-test

```gherkin
Given the shop manifest with a column on_day date with accepted values "2026-01-01" added to product, and a shape S with the fields, one at a time,
  {"type": "string", "accepted_values": ["a", 1]}, {"type": "integer", "accepted_values": [1, true]}, {"type": "date", "accepted_values": ["2026-01-01"]}, {"column": "product.on_day"}, {"type": "decimal(5,0)", "accepted_values": [1, 2]} and {"type": "boolean", "accepted_values": [true]}
When compile_api is called for each
Then the first three each give one E404, the first two at "/api/shapes/S/f" and the third at the field or its accepted_values, each message containing "f"; the fourth gives a field of type "date" with accepted_values None; and the last two keep their accepted_values
```
