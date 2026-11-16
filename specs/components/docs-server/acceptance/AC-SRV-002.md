# AC-SRV-002

Covers: R-SRV-002
Kind: generated-test

```gherkin
Given the same server and a file secret.txt in the directory's parent
When POST /, GET /../secret.txt, GET /%2e%2e/secret.txt, GET /missing and GET /sub/ (an existing subdirectory) are requested
Then they return 405, 404, 404, 404 and 404
```
