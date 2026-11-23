# AC-VINT-009

Covers: R-VINT-005
Kind: llm-judge

Wiring a live page cannot be called from a test: `init` takes the DOM.

```gherkin
Given the asset's init(document) function
When it is read against the init paragraph of interface/assets/explorer.js.md
Then it reads #dmt-data, feeds reduce with load, search, choose (from click listeners attached to each rendered .dmt-result after every results effect), select, key, filters and columnMode events from the stated sources, applies effects through a table keyed by effect type (dmt:viewer dispatch, detail and results innerHTML, search value, history.replaceState, focus), and contains no comparison, logical or arithmetic operator, boolean literal or condition
```
