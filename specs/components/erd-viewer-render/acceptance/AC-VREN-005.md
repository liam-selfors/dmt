# AC-VREN-005

Covers: R-VREN-004
Kind: generated-test

`D`, `S0` as in AC-VREN-004, with `D.graph.edges` = one edge `{id: "e", source: "a", target: "b", cardinality: "many_to_one", optional: false, change: null}` and every layout's `routes` `{e: [[360, 136], [300, 136], [300, 36], [240, 36]]}`. `S1` is `S0` with `highlight` ["a"]; `S2` is `S0` with `transform` `{scale: 1, tx: 0, ty: 80}` and `viewport` `{w: 640, h: 480}`.

```gherkin
Given the asset run through asset_runner
When sceneSvg(D, S1) is called
Then it equals "<svg class=\"dmt-viewer\" width=\"720\" height=\"400\"><g transform=\"translate(40 40) scale(1)\">" + edgeSvg(e, route) + nodeSvg(a, pos a, "keys", "dmt-highlight") + nodeSvg(b, pos b, "keys", "dmt-dim") + "</g></svg>"
And sceneSvg of S0 with visible ["b"] has no "dmt-edge" and exactly one "dmt-node"

When minimapSvg(D, S2) is called
Then it equals "<svg class=\"dmt-minimap\" width=\"160\" height=\"120\"><rect x=\"0\" y=\"20\" width=\"60\" height=\"18\"/><rect x=\"90\" y=\"45\" width=\"60\" height=\"18\"/><rect class=\"dmt-minimap-view\" x=\"0\" y=\"0\" width=\"160\" height=\"120\"/></svg>"

When exportSvg(D, S1) is called
Then it starts with "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"680\" height=\"360\" viewBox=\"0 0 680 360\"><style>", contains "<g transform=\"translate(20 20)\">" + edgeSvg(e, route) + nodeSvg(a, pos a, "keys", "") + nodeSvg(b, pos b, "keys", ""), ends with "</g></svg>", and parses with xml.etree.ElementTree
```
