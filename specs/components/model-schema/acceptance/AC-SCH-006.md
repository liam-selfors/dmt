# AC-SCH-006

Covers: R-SCH-005
Kind: generated-test

```gherkin
Given the document {"version": 1, "api": {"title": "Shop", "current_user": {"entity": "ref('app_user')"}, "not_found": {"app_user": "unknown_user"}, "max_body_bytes": 65536,
  "resources": [{"entity": "ref('product')", "path": "/products", "key": "slug", "columns": ["slug", "name"], "access": "public", "operations": {"list": {"filters": ["kind"], "sort": ["-name", "slug"], "page_size": 20}, "get": {}, "create": {"columns": ["slug"], "access": "signed_in", "guard": "a.b:c", "conflict": "taken"}}}],
  "routes": [{"name": "order_product", "method": "post", "path": "/products/{product.slug}/orders", "handler": "shop.rules:order", "lock": "ref('orders')", "body": "NewOrder", "query": {"dry": {"type": "boolean", "required": false}}, "response": ["Order"], "status": 201, "refusals": {"sold_out": 409}}],
  "shapes": {"NewOrder": {"n": {"type": "integer", "min": 1, "max": 9}}, "Order": {"p": {"column": "product.slug"}, "lines": ["NewOrder"], "on": "date"}}}}
When validate is called on it
Then it returns an empty list
When it is called on a copy with, one at a time: api.colour 1; the resource's path "products"; the route's path "/a/{product}"; handler "shop.rules"; refusals {"Sold Out": 409}; refusals {"sold_out": 500}; page_size 0; max_body_bytes 0; method "GET"; operations {}; response ["Order", "Order"]; an extra shape "order"; the resource without entity; column "slug" in place of "product.slug"
Then each gives exactly one issue, whose messages are in turn "unknown key colour", "invalid path products", "invalid path /a/{product}", "invalid import path shop.rules", "invalid code Sold Out", "must be between 400 and 499", "must be between 1 and 200", "must be at least 1", "must be one of get, post, put, patch, delete", "must not be empty", "must have exactly one item", "invalid name order", "missing required key entity" and "invalid column reference slug"
```
