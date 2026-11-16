# AC-VREN-001

Covers: R-VREN-001
Kind: generated-test

```gherkin
Given script() evaluated in node with vm.runInThisContext after setting globalThis.DMT = {keep: 1}
When DMT.render.fitTransform({w: 1000, h: 500}, {w: 600, h: 400}), fitTransform({w: 10, h: 10}, {w: 600, h: 400}), areaColor("sales"), areaColor(null) and changeClass("added") are called
Then DMT.keep is still 1; the first returns scale 0.52 with tx 40 and ty 70; the second scale 2; areaColor("sales") equals the formula value and areaColor(null) "#ffffff"; changeClass gives "chg-added"
```
