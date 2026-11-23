# AC-VREN-002

Covers: R-VREN-002
Kind: generated-test

```gherkin
Given the asset run through asset_runner
When areaColor("sales"), areaColor(null), changeClass("added"), changeClass("dropped"), changeClass(null) and escapeXml("a<b & \"c\" 'd'>") are called
Then they return "hsl(32, 55%, 92%)", "#ffffff", "chg-added", "chg-dropped", "" and "a&lt;b &amp; &quot;c&quot; &#39;d&#39;&gt;"

When crowFoot(100, 50, "right", "many", false) and crowFoot(100, 50, "top", "one", true) are called
Then they return "M 112 50 L 100 44 M 112 50 L 100 50 M 112 50 L 100 56" and "M 106 42 L 94 42 M 104 30 A 4 4 0 1 0 96 30 A 4 4 0 1 0 104 30"
```
