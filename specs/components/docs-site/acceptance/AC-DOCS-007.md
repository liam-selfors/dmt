# AC-DOCS-007

Covers: R-DOCS-003
Kind: llm-judge

Wiring a live page cannot be called from a test: `init` takes the DOM.

```gherkin
Given static/page.js's init(document)
When it is read against interface/assets/page.js.md
Then it wires tab header clicks through tabState, the dictionary filter through rowsHidden, and #dmt-export to a dmt:export event, and contains no comparison, logical or arithmetic operator, boolean literal or condition
```
