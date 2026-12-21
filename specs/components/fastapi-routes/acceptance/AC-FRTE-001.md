# AC-FRTE-001

Covers: R-FRTE-001
Kind: generated-test

```gherkin
Given the shop package with title "Shop", max_body_bytes 50, and the endpoints about (bound get /about), top (bound get /products/top), get_product (/products/{product_slug}) and order (bound post /orders with a body shape, an int query field, a response, status 201 and the refusals {"sold_out": 409, "gone": 410})
When create_app is called with docs False and with docs True
Then both apps have the title "Shop" and those four routes in that order, GET /products/top answers with the handler top's value, and a body of 51 bytes to /orders is 413
And /docs and /openapi.json are 404 on the first; on the second /openapi.json has the operation ids about, top, get_product and order, and order's has the request body, the query parameter, the 201 answer's schema, and 409 and 410 with "sold_out" and "gone" in their descriptions
And no connection was made before the first request, and app.state.engine is a SQLAlchemy Engine
```
