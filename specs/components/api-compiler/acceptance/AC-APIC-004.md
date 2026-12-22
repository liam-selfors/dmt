# AC-APIC-004

Covers: R-APIC-004
Kind: generated-test

```gherkin
Given the shop manifest and a public price resource with the path "/products/{Product.Slug}/prices", columns ["amount", "day"] and the operation list
When compile_api is called
Then the endpoint has path "/products/{product_slug}/prices", parent [["product_id", "product_id"]] and one lookup of entity.shop.product by slug with param product_slug and missing "unknown_product"
And the paths "/a/{ghost.id}", "/a/{product.colour}", "/a/{product.name}", "/a/{product.slug}/{product.product_id}" and "/a/{app_user.handle}" on that resource give in turn E401, E402, E407, E405 and E407, each at "/api/resources/0/path"; the last one's message contains "price" and "app_user"
And "/a/{product.slug}/{app_user.handle}" gives an E409
```
