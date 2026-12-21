# AC-FRT-007

Covers: R-FRT-007
Kind: generated-test

```gherkin
Given PostgreSQL, the runtime, and write routes without refusals whose work, in turn, inserts app_user 1 again; inserts an order for product 99; inserts one while the runtime was made without references; deletes product 1, which has an order; inserts a product with slug null; sets a stock to -1; sets a stock to 2**40; sets a slug to 100 characters; and sets a slug to "a\x00b"
When run is called for each
Then the answers are 409 conflict, 422 unknown_product, 422 unknown_reference, 409 in_use, 422 check_failed, 422 check_failed, and three times 422 invalid_field, and no table changed
```
