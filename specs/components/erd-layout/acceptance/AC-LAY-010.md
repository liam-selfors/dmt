# AC-LAY-010

Covers: R-LAY-005
Kind: generated-test

```gherkin
Given a graph with one node s and one edge ss (s -> s), and column_mode none
When layout is called with LR and with TB
Then LR gives width 280 and height 36, and TB width 240 and height 76
And for nodes c, x, y with edges ex (x -> c), xy (x -> y) and yx (y -> x), LR gives width 620 and height 112
And for two graphs in one, s with ss and a single node z, LR gives s at (0, 0), z at (0, 116), width 280 and height 152
```
