# AC-RS-002

Covers: R-RS-002
Kind: generated-test

```gherkin
Given dialect()
When render_type is called on string, string(70000), json, uuid, array<integer>, binary(16), and logical_type on "character varying(20)", "super", "varbyte(65535)", "double precision"
Then the results are VARCHAR(65535), UnsupportedOperation, SUPER, CHAR(36), SUPER, VARBYTE(16); string(20), json, binary, float64
```
