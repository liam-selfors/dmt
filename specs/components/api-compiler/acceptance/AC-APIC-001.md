# AC-APIC-001

Covers: R-APIC-001
Kind: generated-test

```gherkin
Given the shop manifest
When compile_api is called with {} , with {"title": "Shop API", "max_body_bytes": 10, "not_found": {"app_user": "unknown_user"}}, and with {"not_found": {"nobody": "x"}, "current_user": {"entity": "ref('ghost')"}}
Then the first gives title "shop", max_body_bytes 1048576, no user, shapes or endpoints, and missing {"entity.shop.app_user": "unknown_app_user", "entity.shop.price": "unknown_price", "entity.shop.product": "unknown_product"}
And the second has title "Shop API", max_body_bytes 10 and unknown_user for app_user
And the third has api None and exactly two issues, E401 at "/api/not_found/nobody" containing "nobody" and E401 at "/api/current_user/entity" containing "ghost"
```
