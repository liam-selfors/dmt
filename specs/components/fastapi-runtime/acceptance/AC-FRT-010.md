# AC-FRT-010

Covers: R-FRT-010
Kind: generated-test

```gherkin
Given a FastAPI app with install(app, max_body_bytes=20), a post endpoint that returns its JSON body's model (one int field n, extra keys forbidden) and a get endpoint that raises HTTPException(418, "tea")
When it is sent a body of exactly 20 bytes, one of 21 bytes, one of 21 bytes in chunks without a Content-Length, {"n": "zebra"}, {"n": 1, "m": 2}, text that is not JSON, and the get
Then the answers are 200, 413 {"error": "body_too_large"} twice, 422 three times with error "invalid_field" and a detail whose items have exactly the keys loc, msg and type, and 418 {"detail": "tea"}
And the first detail names n and does not contain "zebra", and the second names m
```
