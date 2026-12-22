# AC-FRT-001

Covers: R-FRT-001
Kind: generated-test

```gherkin
Given each database, the runtime and a route with write, a lookup of product by slug (missing "unknown_product"), a guard that is true for ada only, and a work that records ctx.user, ctx.path and ctx.body and inserts an order of the user for the product
When run is called with user 2 and slug "atlas", user 1 and slug "none", user 99, and user 1 with slug "atlas" and body {"a": 1}
Then the answers are 403 forbidden, 404 unknown_product, 401 not_signed_in, and 200; work ran once, with ctx.user["handle"] "ada", ctx.path["product"]["stock"] 1 and ctx.body {"a": 1}; assigning to ctx.user["handle"] raises TypeError; and orders has one row
And a public route without a guard that returns {"user": ctx.user} gives null for user 99 and for user None
```
