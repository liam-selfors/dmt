# AC-INTRO-001

Covers: R-INTRO-001
Kind: generated-test

```gherkin
Given a manifest with entities in schemas "Core", "core", "sales" and a source in "erp"
When schemas_for is called with extra ["audit"]
Then the result is ["audit", "Core", "sales"]
```
