# AC-TYPE-005

Covers: R-TYPE-005
Kind: generated-test

```gherkin
Given the pairs (string(10), string(20)), (string(20), string(10)), (char(4), string(4)), (string(9), string), (string, string(9))
When classify_change is called on each pair
Then the results are widening, narrowing, widening, widening, narrowing
```
