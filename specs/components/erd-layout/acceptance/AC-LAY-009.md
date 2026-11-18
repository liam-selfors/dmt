# AC-LAY-009

Covers: R-LAY-006
Kind: generated-test

```gherkin
Given nodes c, x, y with edges ex (x -> c), xy (x -> y), yx (y -> x), and separately a graph with one node s and edge ss (s -> s), column_mode none
When layout is called with LR for both, and with TB for the second
Then x is at (360, 0) and y at (360, 76) with c at (0, 38); xy is [[600, 18], [620, 18], [620, 94], [600, 94]], yx [[600, 94], [620, 94], [620, 18], [600, 18]], ex [[360, 18], [300, 18], [300, 56], [240, 56]];
  ss in LR is [[240, 9], [280, 9], [280, 27], [240, 27]] and in TB [[60, 36], [60, 76], [180, 76], [180, 36]]
```
