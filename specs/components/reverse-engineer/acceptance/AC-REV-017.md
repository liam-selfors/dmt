# AC-REV-017

Covers: R-REV-010
Kind: generated-test

```gherkin
Given a catalog whose platform is {"views": [{"schema": "main", "name": "v", "kind": "view"}]}, and one whose platform is None
When installed_extensions runs on each
Then it returns [] for both
```
