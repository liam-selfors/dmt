# AC-PKG-008

Covers: R-PKG-007
Kind: generated-test

```gherkin
Given a minimal project "shop" whose packages.yml is {"packages": [{"git": "https://u:tok@127.0.0.1:9/x.git", "revision": "v1"}]} (nothing listens on port 9)
When install is called
Then it raises PackageError within 60 seconds, its message contains "https://127.0.0.1:9/x.git", and the message contains neither "tok" nor "u:"
```
