# AC-PKG-003

Covers: R-PKG-003
Kind: generated-test

```gherkin
Given a local git repository (created with git init in a temp dir) holding a minimal project "gitdims" in subdirectory pkg/ with two commits tagged v1 and v2, and a minimal project "shop" whose packages.yml lists it with revision v1 and subdirectory pkg
When install is called
Then dmt_packages/gitdims holds the v1 content, the InstalledPackage commit is the v1 commit hash, and a revision "nope" raises PackageError
```
