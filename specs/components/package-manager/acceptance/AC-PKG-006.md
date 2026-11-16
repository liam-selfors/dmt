# AC-PKG-006

Covers: R-PKG-006
Kind: generated-test

```gherkin
Given an installed package "dims" and a packages.yml then changed to list a missing local path
When install is called, then clean is called, then clean is called again
Then install raises PackageError and dmt_packages/dims still exists; after the first clean dmt_packages is gone; the second clean raises nothing
```
