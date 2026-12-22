# AC-LAY-011

Covers: R-LAY-006
Kind: generated-test

All nodes have no columns and column_mode is none, so each is 240 by 36.

```gherkin
Given nodes a, b, d with edges ba (b -> a), db (d -> b) and da (d -> a)
When layout is called with LR and with TB
Then in LR a, b and d are at (0, 0), (360, 0) and (720, 0), and da is [[720, 18], [660, 18], [660, 56], [300, 56], [300, 18], [240, 18]]; width 960 and height 56
And in TB they are at (0, 0), (0, 156) and (0, 312), and da is [[120, 312], [120, 252], [260, 252], [260, 96], [120, 96], [120, 36]]; width 260 and height 348
```
