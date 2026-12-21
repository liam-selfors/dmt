# AC-MAN-008

Covers: R-MAN-008
Kind: generated-test

```gherkin
Given a Manifest with one node and no api given, and the same manifest with api {"title": "Größe", "endpoints": [{"name": "a", "status": 200}]}
When each is converted with manifest_to_dict, and written and read back with write_manifest and read_manifest
Then the first dict has no key "api" and its manifest read back has api None; the second dict's "api" equals the mapping, its last key is "api", and its manifest read back equals the original; and the two nodes have equal checksums
```
