# AC-APIC-008

Covers: R-APIC-008
Kind: generated-test

```gherkin
Given the shop manifest and the shapes Line {"n": {"type": "int", "min": 1, "max": 9}} and Out {"a": "varchar(5)", "b": ["Line"], "c": {"column": "product.kind"}, "d": {"column": "product.kind", "nullable": true, "accepted_values": ["book"]}, "e": "Line"}
When compile_api is called
Then n has type "integer", min 1 and max 9; a has type "string(5)"; b has shape "Line", list true and type None; c has type "string(20)" and accepted_values ["book", "record"]; d is nullable with accepted_values ["book"]; e has shape "Line" and list false
And a field "Missing" is E403, "integr" E404, {"column": "product.colour"} E402, {"column": "ghost.id"} E401 and {"type": "string", "min": 1} E404
And with shapes A {"b": "B"}, B {"a": ["A"]} and C {"a": "A"}, there is one E403 at "/api/shapes/A" and one at "/api/shapes/B" and no other issue
```
