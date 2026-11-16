# AC-SRV-006

Covers: R-SRV-006
Kind: generated-test

```gherkin
Given a directory with index.html, site.css, app.js and data.bin
When GET /site.css, GET /app.js, GET /data.bin and GET /index.html?x=1#frag are requested
Then their Content-Types are text/css, a JavaScript type, application/octet-stream and text/html; charset=utf-8, and the last returns the index.html body
```
