# AC-VINT-004

Covers: R-VINT-001
Kind: generated-test

```gherkin
Given the evaluated script
When parseHash("#focus=entity.shop.orders&hops=2&q=a%20b&path=x,y") and formatHash({q: "a b", focus: "f"}) are called
Then the first is {focus: "entity.shop.orders", hops: 2, q: "a b", path: ["x", "y"]} and the second "#focus=f&q=a%20b"
```
