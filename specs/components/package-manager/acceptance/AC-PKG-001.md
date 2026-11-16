# AC-PKG-001

Covers: R-PKG-001
Kind: generated-test

```gherkin
Given a minimal project "shop" whose packages.yml lists [{"local": "../dims"}, {"git": "https://u:tok@h/x.git", "revision": "v1"}], and other projects whose packages.yml are {"packages": [{"local": "a", "git": "b"}]}, {"packages": [{"git": "b"}]} and {"packages": [{"local": "a", "colour": 1}]}
When read_packages is called on each, and on a project without packages.yml
Then the first returns PackageSpec(local, "../dims", None, None) and PackageSpec(git, "https://u:tok@h/x.git", "v1", None); the next three raise PackageError; the last returns []
```
