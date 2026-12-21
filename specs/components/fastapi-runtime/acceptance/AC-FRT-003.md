# AC-FRT-003

Covers: R-FRT-003
Kind: generated-test

```gherkin
Given the duckdb database, the runtime and a write route with refusals {"sold_out": 409, "gone": 410} whose work inserts an order and then raises, in turn, ctx.refuse("sold_out"), an exception of a class of the test's own with code "gone", ctx.refuse("other"), ValueError("secret text"), fastapi.HTTPException(418) and sqlalchemy.exc.InvalidRequestError("x", code="gone")
When run is called for each
Then the answers are 409 sold_out, 410 gone and four times 500 internal_error, with exactly the key error; "secret text" is in the log of dmt.api with the route's name but not in the answer; the two refusals logged nothing; and orders is empty
```
