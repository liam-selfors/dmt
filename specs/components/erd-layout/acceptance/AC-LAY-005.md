# AC-LAY-005

Covers: R-LAY-005
Kind: generated-test

```gherkin
Given a reaches b (b layer 0, a layer 1) with column_mode none
When layout is called with LR and with TB
Then in LR b.x is 0, a.x is 360, width 600; in TB b.y is 0 and a.y is 156
```
