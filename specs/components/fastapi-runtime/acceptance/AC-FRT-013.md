# AC-FRT-013

Covers: R-FRT-013
Kind: generated-test

```gherkin
Given an app with install(app, max_body_bytes=1000) and a POST route /items whose body has only optional fields and whose handler records each call, driven directly as an ASGI app (no test client)
When a POST /items without Content-Length is sent as the messages {"type": "http.request", "body": b"{}", "more_body": true} and then {"type": "http.disconnect"}
Then the call returns without error, the handler was never called, and no "http.response.start" message was sent
And the same request sent as {"type": "http.request", "body": b"{}", "more_body": true} and then {"type": "http.request", "body": b"", "more_body": false} calls the handler once and answers with the route's status
```
