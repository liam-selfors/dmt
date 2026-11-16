# AC-TYPE-009

Covers: R-TYPE-006
Kind: generated-test

```gherkin
Given the pairs (integer, bigint), (string(10), char(3)), (decimal(10,2), decimal(18,2)), (decimal(10,2), decimal(10,3)), (uuid, string), (integer, decimal(10,0)), (binary(16), binary), (date, timestamp)
When fk_compatible is called on each pair
Then the results are True, True, True, False, False, False, True, False
```
