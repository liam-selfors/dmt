# AC-PKG-005

Covers: R-PKG-005
Kind: generated-test

```gherkin
Given minimal projects "shop" (packages: local a), "a" (packages: local ../b, relative to a) and "b", and a variant where "shop" also lists a different directory whose project is named "b"
When install is called
Then dmt_packages holds a and b; the variant raises PackageError naming both locations
```
