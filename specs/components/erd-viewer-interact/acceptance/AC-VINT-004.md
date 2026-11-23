# AC-VINT-004

Covers: R-VINT-001
Kind: generated-test

```gherkin
Given the asset run through asset_runner
When parseHash("#focus=entity.shop.orders&hops=2&q=a%20b&path=x,y"), parseHash(""), formatHash({q: "a b", focus: "f"}), formatHash({focus: "f", hops: 2, q: "", path: ["a b", "c"]}) and formatHash({}) are called
Then they return {focus: "entity.shop.orders", hops: 2, q: "a b", path: ["x", "y"]}, {}, "#focus=f&q=a%20b", "#focus=f&hops=2&path=a%20b,c" and ""
```
