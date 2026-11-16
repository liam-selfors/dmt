# AC-PKG-002

Covers: R-PKG-002
Kind: generated-test

```gherkin
Given a minimal project "shop" with packages.yml [{"local": "vendor/dims_src"}] where vendor/dims_src holds a minimal project "dims", models/d.yml and a target/ directory, and a second project pointing at a directory with no dmt_project.yml
When install is called
Then dmt_packages/dims/models/d.yml exists, dmt_packages/dims/target does not, the result is one InstalledPackage named "dims" with kind local and commit None; the second raises PackageError
```
