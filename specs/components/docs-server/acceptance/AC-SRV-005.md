# AC-SRV-005

Covers: R-SRV-005
Kind: generated-test

```gherkin
Given a directory with index.html of 11 bytes served by make_server(dir, port=0) in a thread
When GET /, GET /missing and DELETE / are requested with http.client, and "HEAD / HTTP/1.1" with a Host header is sent on a raw socket and the socket read until the server closes it or 1 second passes
Then GET has Content-Length 11; the raw HEAD reply has Content-Length 11 and no bytes after the blank line ending its headers; the 404 and 405 have Content-Length 0 and empty bodies; all have Cache-Control no-store; the 405 has Allow "GET, HEAD" and the 404 has no Allow header
```
