# AC-TYPE-006

Covers: R-TYPE-005
Kind: generated-test

```gherkin
Given the pairs (smallint, bigint), (bigint, integer), (integer, decimal(12,2)), (integer, decimal(11,2)), (decimal(10,2), decimal(12,3)), (decimal(10,2), decimal(10,3)), (decimal(10,0), bigint)
When classify_change is called on each pair
Then the results are widening, narrowing, widening, narrowing, widening,
  narrowing, narrowing
```
