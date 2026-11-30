# AC-VREN-008

Covers: R-VREN-007
Kind: generated-test

`D` is AC-VREN-004's data with AC-VREN-005's edge and routes. The test writes `<tmp>/page.html`: `<style>` with `stylesheet()` and `#dmt-erd{width:720px;height:400px}`, then `<div id="dmt-erd"></div>`, `<pre id="log"></pre>`, `<script type="application/json" id="dmt-data">` with `json.dumps(D)`, a classic `<script>` that appends `JSON.stringify(e.detail)` plus `"\n"` to `#log` for every `dmt:select` event on `document`, and defines `window.send = (d) => document.dispatchEvent(new CustomEvent("dmt:viewer", {detail: d}))` and `window.size = (w, h) => { const s = document.querySelector("#dmt-erd").style; s.width = w + "px"; s.height = h + "px"; }`, four `<button>`s with ids `hl`, `fit`, `small` and `ex` whose `onclick` calls `send({type: "highlight", ids: ["a"]})`, `send({type: "fit"})`, `size(360, 200)` and `document.dispatchEvent(new CustomEvent("dmt:export"))`, and finally `<script type="module">` with `asset_text()` and `init(document);`. The browser fixture opens it at 1280 by 800. `G` is `css=.dmt-viewer > g`.

```gherkin
Given that page opened
Then console_errors() and blocked_requests() are [], `css=#dmt-erd` has class attribute containing "dmt-viewer-host", `css=.dmt-viewer` has width "720" and height "400", G's transform is "translate(40 40) scale(1)", `css=.dmt-node` count is 2 and `css=.dmt-edge` count is 1
And the box of `css=.dmt-minimap` lies inside the box of `css=#dmt-erd`, its right edge within 12 pixels of the host's right edge and its bottom edge within 12 pixels of the host's bottom edge
When `css=button#small` is clicked
Then `css=.dmt-viewer` has width "360" and height "200" and G's transform is "translate(60 40) scale(0.375)"
When `css=.dmt-viewer` is dragged by (30, 10) and then `css=button#fit` is clicked
Then G's transform is "translate(60 40) scale(0.375)" again
When `css=.dmt-node[data-id="a"]` is clicked, then clicked with modifiers ("Shift",)
Then `css=#log` text is "{\"id\":\"a\",\"shift\":false}\n{\"id\":\"a\",\"shift\":true}"
When `css=button#hl` is clicked
Then `css=.dmt-node[data-id="a"]` class attribute contains "dmt-highlight" and `css=.dmt-node[data-id="b"]` class attribute contains "dmt-dim"
When `css=button#ex` is clicked
Then downloads() is one file named erd.svg whose text starts with "<svg xmlns=\"http://www.w3.org/2000/svg\""
And console_errors() is []
```
