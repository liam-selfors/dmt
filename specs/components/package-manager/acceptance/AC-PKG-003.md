# AC-PKG-003

Covers: R-PKG-003
Kind: generated-test

```gherkin
Given a local git repository (created with git init in a temp dir) holding a minimal project "gitdims" in subdirectory pkg/ with two commits tagged v1 and v2, and a minimal project "shop" whose packages.yml lists it with revision v1 and subdirectory pkg
When install is called
Then dmt_packages/gitdims holds the v1 content, the InstalledPackage commit is the v1 commit hash, assigning `commit` on that InstalledPackage raises dataclasses.FrozenInstanceError, package-lock.yml reads exactly the lines `packages_sha256: <SHA-256 hex of packages.yml>`, `packages:`, `- git: <repository path>`, `  revision: v1`, `  subdirectory: pkg`, `  commit: <v1 commit hash>` (newline-terminated, keys in that order), and a revision "nope" raises PackageError
```
