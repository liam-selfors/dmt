# AC-DOCS-003

Covers: R-DOCS-003
Kind: generated-test

```gherkin
Given the asset static/page.js run through asset_runner
When rowsHidden([["entity.shop.orders", "id"], ["entity.shop.customer", "Email"]], " EMAIL "), rowsHidden(same rows, ""), and rowsHidden(same rows, "zz") are called
Then they return [true, false], [false, false] and [true, true]

When tabState(["tab-diagram", "tab-dictionary", "tab-constraints"], "tab-dictionary") and tabState(the same ids, "nope") are called
Then the first is {active: {"tab-diagram": false, "tab-dictionary": true, "tab-constraints": false}, hidden: {"tab-diagram": true, "tab-dictionary": false, "tab-constraints": true}} and the second has only "tab-diagram" active and not hidden
```
