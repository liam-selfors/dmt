# AC-VREN-001

Covers: R-VREN-001
Kind: generated-test

Layout `L1`: `positions` a `{x: 0, y: 0, w: 240, h: 72}`, b `{x: 1000, y: 0, w: 240, h: 72}`, c `{x: -400, y: 0, w: 240, h: 72}`, `width` 640, `height` 480. `T1` is `{scale: 1, tx: 0, ty: 0}`.

```gherkin
Given the asset run through asset_runner
When fitTransform({w: 1000, h: 500}, {w: 600, h: 400}) and fitTransform({x: 100, y: 50, w: 200, h: 100}, {w: 600, h: 400}, 0) are called
Then they return {scale: 0.52, tx: 40, ty: 70} and {scale: 2, tx: -100, ty: 0}

When visibleIds(L1, T1, {w: 800, h: 600}) and visibleIds(L1, T1, {w: 800, h: 600}, 300) are called
Then they return ["a"] and ["a", "b", "c"]

When minimapRect(L1, {scale: 2, tx: -100, ty: -60}, {w: 400, h: 300}) and minimapRect(L1, {scale: 1, tx: 320, ty: 0}, {w: 1280, h: 480}) are called
Then they return {k: 0.25, ox: 0, oy: 0, x: 12.5, y: 7.5, w: 50, h: 37.5} and {k: 0.125, ox: 40, oy: 30, x: 0, y: 30, w: 160, h: 60}
```
