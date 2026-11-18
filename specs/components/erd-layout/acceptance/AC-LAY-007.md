# AC-LAY-007

Covers: R-LAY-005
Kind: generated-test

```gherkin
Given a graph with nodes p1, p2 and c1 (all with no columns) and edges e1 (c1 -> p1) and e2 (c1 -> p2), and column_mode none
When layout is called with LR
Then positions are p1 (0, 0, 240, 36), p2 (0, 76, 240, 36), c1 (360, 38, 240, 36); width 600, height 112; routes e1 [[360, 56], [300, 56], [300, 18], [240, 18]] and e2 [[360, 56], [300, 56], [300, 94], [240, 94]]
```
