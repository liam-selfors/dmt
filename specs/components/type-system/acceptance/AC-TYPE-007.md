# AC-TYPE-007

Covers: R-TYPE-005
Kind: generated-test

```gherkin
Given the pairs (float32, float64), (integer, float64), (bigint, float64), (date, timestamp), (timestamp, timestamp_tz), (uuid, string(36)), (uuid, string(35)), (integer, string), (boolean, integer), (decimal(10,2), decimal(10,2))
When classify_change is called on each pair
Then the results are widening, widening, narrowing, widening, narrowing,
  widening, incompatible, incompatible, incompatible, identical
```
