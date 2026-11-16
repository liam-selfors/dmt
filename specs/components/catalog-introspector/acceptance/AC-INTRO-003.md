# AC-INTRO-003

Covers: R-INTRO-003
Kind: generated-test

```gherkin
Given a catalog Manifest with one table node
When write_catalog(catalog, <tmp>/target) is called
Then <tmp>/target/catalog.json exists and manifest-types read_manifest returns a manifest equal to it
```
