# AC-PKG-001

Covers: R-PKG-001
Kind: generated-test

```gherkin
Given a minimal project "shop" whose packages.yml is {"packages": [{"local": "../dims"}, {"git": "https://u:tok@h/x.git", "revision": "v1"}]} and a fifth project whose packages.yml is a top-level list [{"local": "a"}], and other projects whose packages.yml are {"packages": [{"local": "a", "git": "b"}]}, {"packages": [{"git": "b"}]} {"packages": [{"local": "a", "colour": 1}]} and {"packages": ["a"]}
When read_packages is called on each, and on a project without packages.yml
Then the first returns PackageSpec(local, "../dims", None, None) and PackageSpec(git, "https://u:tok@h/x.git", "v1", None); the second, third, fourth and fifth of the other projects and the top-level-list project raise PackageError; assigning `location` on a returned PackageSpec raises dataclasses.FrozenInstanceError; the project without packages.yml returns []
```
