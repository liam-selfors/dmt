# AC-RS-008

Covers: R-RS-003
Kind: generated-test

`d` is `dialect()`; node `o` is `orders` in schema `core`.

```gherkin
Given d
When alter_column_type is called on o for note string(40) with old note bigint, for note bigint with old note string(20), and for note string(40) with no old column
Then each raises UnsupportedOperation
```
