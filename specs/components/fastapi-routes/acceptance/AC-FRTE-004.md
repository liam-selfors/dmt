# AC-FRTE-004

Covers: R-FRTE-004
Kind: generated-test

```gherkin
Given the shop package with public endpoints list_product (/products, columns slug and kind, filter kind, sort kind descending then product_id, page_size 2), get_product by slug and list_price (/products/{product_slug}/prices, columns day and amount, sort day descending, parent product_id), and the products a (kind x), b (kind y), c (no kind) and d (kind x), with two prices for a and one for b
When the routes are requested
Then /products gives b, a; /products?limit=4 gives b, a, d, c; ?limit=2&offset=2 gives d, c; ?kind=x gives a, d; ?kind=x' OR '1'='1 gives []; ?limit=0, ?limit=201 and ?offset=-1 are 422
And /products/a is {"slug": "a", "kind": "x"}; /products/a/prices gives a's two prices, newest first, amounts as numbers; and /products/none/prices is 404
And with SQLAlchemy's statement events recorded, /products runs one SELECT whose text contains no value of the request, and /products/a runs one SELECT
```
