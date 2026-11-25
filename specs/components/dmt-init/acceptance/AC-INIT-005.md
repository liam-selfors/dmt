# AC-INIT-005

Covers: R-INIT-002
Kind: generated-test

```gherkin
Given scaffold("shop", <tmp>/shop) has run
When models/example.yml is read, and compile-task's main runs ["compile", "--project-dir", <tmp>/shop, "--profiles-dir", <tmp>/shop]
Then the file text equals the block in interface/data/Scaffold.md byte for byte
And main returns 0, nothing on stderr contains "error", and target/manifest.json holds entity nodes customer and orders, orders having one check with expression "amount >= 0"
```
