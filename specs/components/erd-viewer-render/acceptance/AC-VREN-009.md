# AC-VREN-009

Covers: R-VREN-001
Kind: generated-test

```gherkin
Given the asset run through asset_runner
When pointerOffset(130, 90, {left: 100, top: 50, width: 400, height: 300}) and pointerOffset(100.5, 50, {left: 100, top: 50.25, width: 1, height: 1}) are called
Then they return {x: 30, y: 40} and {x: 0.5, y: -0.25}
And the asset exports exactly the fifteen functions of interface/assets/viewer.js.md, pointerOffset among them
```
