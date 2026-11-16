# AC-TYPE-010

Covers: R-TYPE-007
Kind: generated-test

```gherkin
Given parse_type("VARCHAR( 20 )") and parse_type("string(20)")
When both are used as keys of one dict and assigning a field of one is attempted
Then they are equal, the dict has one key, and the assignment raises an exception
```
