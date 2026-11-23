# AC-VINT-007

Covers: R-VINT-003
Kind: generated-test

`G`, `D(n)` as in AC-VINT-006; `S` is the state of reduce(initialState(), {type: "load", hash: "#focus=orders&hops=2"}, G).

```gherkin
Given the asset run through asset_runner
When reduce(S, e, G) is called for each event e below
Then the effects are:
  {type: "select", id: "line", shift: true} → [{type: "viewer", event: {type: "highlight", ids: ["orders", "line"]}}, {type: "hash", value: "#focus=orders&hops=2&path=orders,line"}], with state.path ["orders", "line"]
  {type: "select", id: "orders", shift: true} → [{type: "detail", html: D("orders")}]
  {type: "select", id: "region", shift: false} → [{type: "detail", html: D("region")}], with state.selected "region" and path []
  {type: "select", id: "zz", shift: true} → [], with the state equal to S
  {type: "key", key: "Escape", tag: "DIV"} → [{type: "viewer", event: {type: "highlight", ids: []}}, {type: "searchText", text: ""}, {type: "results", html: ""}, {type: "hash", value: "#"}], with state {focus: null, hops: 2, q: "", path: [], selected: null}
  {type: "key", key: "/", tag: "DIV"} → [{type: "focusSearch"}]; {type: "key", key: "f", tag: "DIV"} → [{type: "viewer", event: {type: "fit"}}]; {type: "key", key: "f", tag: "INPUT"} → []; {type: "key", key: "x", tag: "DIV"} → []
  {type: "filters", filters: {schemas: ["core"]}} → [{type: "viewer", event: {type: "visible", ids: ["customer", "line", "orders", "region"]}}]
  {type: "filters", filters: {schemas: [], tags: [], subjectAreas: [], packages: [], changedOnly: false}} → [{type: "viewer", event: {type: "visible", ids: null}}]
  {type: "columnMode", mode: "all"} → [{type: "viewer", event: {type: "columnMode", mode: "all"}}]
  {type: "bogus"} → [], with the state equal to S
```
