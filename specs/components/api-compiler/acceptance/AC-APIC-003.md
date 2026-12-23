# AC-APIC-003

Covers: R-APIC-003
Kind: generated-test

```gherkin
Given the shop manifest and public resources with the operation get: product with key "slug", price without key and app_user without key
When compile_api is called
Then their paths are "/products/{product_slug}", "/prices/{price_product_id}/{price_day}" and "/users/{app_user_user_id}", and price's one lookup has the entity entity.shop.price, both columns with those params, and missing "unknown_price"
And product with key "name" is E407 at "/api/resources/0/key", and price with path "/products/{product.slug}/prices" and get is E409 at "/api/resources/1/operations/get"
```
