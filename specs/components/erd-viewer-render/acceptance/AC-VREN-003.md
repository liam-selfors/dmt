# AC-VREN-003

Covers: R-VREN-002
Kind: generated-test

Node `N`: `{id: "e.s.a<b", name: "a<b", subject_area: null, change: "added", columns: [{name: "id", type: "bigint", pk: true, fk: false, unique: false}, {name: "x", type: "int", pk: false, fk: true, unique: false}, {name: "n", type: "text", pk: false, fk: false, unique: false}]}`; `P` is `{x: 10, y: 20, w: 240, h: 90}`. Edge `E`: `{id: "e1", cardinality: "many_to_one", optional: true, change: null}`; route `R`: `[[360, 55], [300, 55], [300, 36], [240, 36]]`.

```gherkin
Given the asset run through asset_runner
When nodeSvg(N, P, "keys", "dmt-dim") is called
Then it returns "<g class=\"dmt-node chg-added dmt-dim\" data-id=\"e.s.a&lt;b\" transform=\"translate(10 20)\"><rect width=\"240\" height=\"90\" fill=\"#ffffff\"/><text class=\"dmt-title\" x=\"8\" y=\"20\">a&lt;b</text><text class=\"dmt-col\" x=\"8\" y=\"42\">🔑 id bigint</text><text class=\"dmt-col\" x=\"8\" y=\"60\">🔗 x int</text></g>"
And nodeSvg(N, P, "all", "") ends with "<text class=\"dmt-col\" x=\"8\" y=\"78\">n text</text></g>" and starts with "<g class=\"dmt-node chg-added\" "
And nodeSvg with N's change null, mode "none" and cls "" starts with "<g class=\"dmt-node\" " and has no "dmt-col"

When edgeSvg(E, R) is called
Then it returns "<g class=\"dmt-edge\" data-id=\"e1\"><path d=\"M 360 55 L 300 55 L 300 36 L 240 36\"/><path class=\"dmt-marker\" d=\"M 348 55 L 360 61 M 348 55 L 360 55 M 348 55 L 360 49\"/><path class=\"dmt-marker\" d=\"M 248 30 L 248 42 M 264 36 A 4 4 0 1 0 256 36 A 4 4 0 1 0 264 36\"/></g>"
And with E's cardinality "one_to_one" its first marker's d is "M 352 61 L 352 49"
```
