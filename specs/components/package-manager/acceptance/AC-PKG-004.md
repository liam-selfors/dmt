# AC-PKG-004

Covers: R-PKG-004
Kind: generated-test

```gherkin
Given that repository and project after a first install at revision "main" (writing package-lock.yml with commit C1), then a new commit C2 on main
When install is called again, then with upgrade True, then after editing packages.yml whitespace
Then the second install stays at C1, the upgrade moves to C2 and rewrites the lock with commit C2, and the edited packages.yml installs C2 because the lock hash no longer matches
```
