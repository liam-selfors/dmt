# AC-FRTE-003

Covers: R-FRTE-003
Kind: generated-test

```gherkin
Given the shop package with a post route order at /products/{product_slug}/orders, signed_in, with lock product, a body shape (class: integer; note: string, not required), the query fields dry (boolean) and n (integer), both not required, a response list of a shape and status 201, and a get route peek; both handlers return what they were given in ctx
When POST /products/atlas/orders?n=2 is sent as user 1 with {"class": 3}
Then the answer is 201, and the handler saw body {"class": 3}, query {"n": 2}, path product's name and user's handle
And without the header it is 401 not_signed_in even when n is "x"; with n=x and the header 422 invalid_field; with slug none 404; and GET peek's ctx.body is None
And the Route of order has write True and lock "product", and that of peek has write False
```
