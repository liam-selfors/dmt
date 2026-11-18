# AC-VINT-006

Covers: R-VINT-003
Kind: generated-test

Run under `node`: before evaluating `script()`, set `globalThis.location = {hash: "#focus=orders&hops=2"}` and `globalThis.document` to a stub whose `addEventListener(type, fn)` records handlers by type. `viewer` is a fake recording every call to `fit`, `highlight`, `setVisible` and `center` (with arguments) and storing handlers given to `on(event, fn)`. `elements` holds stubs for `search`, `results`, `filters`, `detail` and `columnMode`, each with `value` `""`, `innerHTML` `""`, `checked` false, a recording `addEventListener`, a recording `focus()`, and `querySelectorAll()` returning `[]`. The graph is AC-VINT-002's chain (line → orders → customer → region, plus unconnected z; node ids are the names). The test defines no function named after `erd-graph`'s interface.

```gherkin
Given the stubs above
When DMT.createExplorer(viewer, graph, elements) is called
Then viewer.highlight was called with ["customer", "line", "orders", "region"] (orders' 2-hop neighbourhood restored from the hash) and elements.detail.innerHTML contains "<h2>orders</h2>"

When the document's keydown handlers receive {key: "Shift"}, then the viewer's select handler receives "line", then keyup receives {key: "Shift"}
Then the last viewer.highlight call is with ["orders", "line"] and location.hash contains "path="

When the document's keydown handlers receive {key: "f", target: {tagName: "DIV"}, preventDefault() {}}
Then viewer.fit was called again

When the document's keydown handlers receive {key: "/", target: {tagName: "DIV"}, preventDefault() {}}
Then elements.search.focus was called

When the document's keydown handlers receive {key: "Escape", target: {tagName: "DIV"}, preventDefault() {}}
Then location.hash contains neither "focus=" nor "path="
```
