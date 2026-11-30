# AC-VREN-004

Covers: R-VREN-003
Kind: generated-test

`D`: graph nodes a and b (names "a", "b", no columns, `subject_area` and `change` null), one edge; `layouts.keys`, `.all`, `.none` each `{positions: {a: {x: 0, y: 0, w: 240, h: 72}, b: {x: 360, y: 100, w: 240, h: 72}}, routes: {}, width: 640, height: 320}`. `V` is `{w: 720, h: 400}`; `S0` is `initialState(D, V)`. Numbers compare within 1e-9.

```gherkin
Given the asset run through asset_runner
When initialState(D, V) is called
Then it is {mode: "keys", transform: {scale: 1, tx: 40, ty: 40}, viewport: {w: 720, h: 400}, highlight: [], visible: null, fitted: true}

When reduce(S0, e, D) is called for each event e below
Then the transform becomes:
  {type: "drag", dx: 10, dy: -5} → tx 50, ty 35
  {type: "wheel", deltaY: -1, x: 360, y: 200} → scale 1.1, tx 8, ty 24
  {type: "center", id: "b"} → tx -120, ty 64; {type: "center", id: "zz"} → unchanged
  {type: "fit", ids: ["b", "zz"]} → scale 2, tx -600, ty -72; {type: "fit", ids: ["zz"]} → S0's
  {type: "minimap", x: 40, y: 20} → tx 220, ty 220
And reduce of S0 with transform scale 4 and {type: "wheel", deltaY: -1, x: 5, y: 5} keeps scale 4, tx 40, ty 40
And {type: "highlight", ids: ["b", "a", "b"]} gives highlight ["a", "b"]; {type: "visible", ids: ["b"]} visible ["b"]; {type: "visible", ids: null} visible null
And {type: "columnMode", mode: "all"} gives mode "all"; mode "bogus" and {type: "nope"} give a state equal to S0; {type: "resize", w: 360, h: 200} gives viewport {w: 360, h: 200} and transform scale 0.375, tx 60, ty 40 (refitted, since S0 is fitted)
And drag, wheel, minimap, center "b" and fit with ids ["b"] each give fitted false, {type: "fit"} after any of them gives fitted true, and reduce of the drag result with {type: "resize", w: 360, h: 200} keeps tx 50, ty 35 and scale 1
And S0 is unchanged after every call
```
