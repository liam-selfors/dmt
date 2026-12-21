# AC-FRT-008

Covers: R-FRT-008
Kind: generated-test

```gherkin
Given the duckdb database, the runtime, and write routes without refusals whose work, in turn, inserts app_user 1 again; inserts an order for product 99; deletes product 1, which has an order; inserts a product with slug null; sets a stock to -1; and sets a stock to 2**40
When run is called for each
Then the answers are 409 conflict, 422 unknown_reference, 409 in_use, 422 check_failed, 422 check_failed and 422 invalid_field, and no table changed
```
