# AC-LAY-002

Covers: R-LAY-002
Kind: generated-test

```gherkin
Given nodes a, b, c, d where a references b, b references c, d references c, and x and y reference each other and x references c
When layout is called
Then c is layer 0, b and d layer 1, a layer 2, and x and y both layer 1
```
