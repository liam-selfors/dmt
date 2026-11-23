# AC-LAY-004

Covers: R-LAY-004
Kind: generated-test

```gherkin
Given two components, one with 3 nodes and one with 1 node
When layout is called with LR
Then the 3-node component occupies y from 0 and the single node is below it by at least 80, and no two node rectangles intersect
```
