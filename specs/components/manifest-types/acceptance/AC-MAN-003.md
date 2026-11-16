# AC-MAN-003

Covers: R-MAN-003
Kind: generated-test

```gherkin
Given a manifest with nodes "entity.p.b" and "entity.p.a" and a path <tmp>/x/manifest.json
When write_manifest is called twice to two paths and read_manifest reads one back
Then both files are byte-identical, end with a newline, list "entity.p.a" before "entity.p.b",
  and the read manifest equals the original; read_manifest on a missing path raises ManifestFormatError
```
