# AC-APIC-007

Covers: R-APIC-007
Kind: generated-test

```gherkin
Given the shop manifest, the shapes New {"n": "integer"} and Out {"s": "string"}, and the public route order: post "/products/{product.slug}/orders", handler "m.n:f", lock ref('price'), body New, query {"dry": {"type": "boolean", "required": false}}, response ["Out"], status 201, refusals {"sold_out": 409}
When compile_api is called
Then the endpoint has kind "bound", method "post", handler "m.n:f", lock "entity.shop.price", body "New", one query field dry of type boolean that is not required, response {"shape": "Out", "list": true}, status 201, those refusals and one lookup; with response "Out" its list is false, and without response it is None
And as a get it gives E405 at the lock and at the body; with body "Nope", E403 at the body; with a query field of type "New", one of type ["integer"] and one with nullable true, E404 at each; and with a query field named product_slug, E405
```
