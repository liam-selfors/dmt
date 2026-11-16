# AC-STATE-002

Covers: R-STATE-002
Kind: generated-test

```gherkin
Given a manifest written with manifest-types write_manifest to <tmp>/prod/manifest.json, and an empty directory <tmp>/empty
When load_state is called on <tmp>/prod and on <tmp>/empty
Then the first equals the written manifest and the second raises the manifest-types ManifestFormatError
```
