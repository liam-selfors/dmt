# AC-APIC-002

Covers: R-APIC-002
Kind: generated-test

```gherkin
Given the shop manifest and the resources
  {"entity": "ref('app_user')", "path": "/users", "access": "public", "operations": {"list": {}}} and
  {"entity": "ref('product')", "path": "/products", "key": "slug", "columns": ["SLUG", "name", "kind"], "access": "public", "operations": {"list": {"filters": ["kind"], "sort": ["-name"], "page_size": 20, "access": "public"}}} and a third equal to the second but with path "/goods"
When compile_api is called
Then the endpoints are, in order, list_product_2 (path "/goods"), list_product and list_app_user; list_app_user has columns ["user_id", "handle", "is_admin"], sort user_id ascending and page_size 50
And list_product has columns ["slug", "name", "kind"], filters ["kind"], page_size 20 and sort name descending then product_id ascending
And with "colour" added to the second resource's columns and "name" twice in its sort, the issues are E402 at "/api/resources/1/columns/3" containing "product" and "colour", and E405 at "/api/resources/1/operations/list/sort/1"
```
