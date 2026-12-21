# AC-APIC-010

Covers: R-APIC-010
Kind: generated-test

```gherkin
Given the shop manifest, a public product resource at "/products" with key slug and the operations get and list, and the public bound get routes top at "/products/top", any at "/{product.slug}" and about at "/about"
When compile_api is called
Then the endpoints are, in order, about, list_product, top, get_product and any
And with the route "any" moved to "/products/{product.product_id}" there is one E405 at its path naming "any" and "get_product"; with the route top renamed list_product, one E405 at its name; with two routes named top at different paths, one E405 at the second's name; and a post route at "/products/top" beside the get is no collision
And with a column limit integer added to product, returned and in filters, there is one E405 at the filter
```
