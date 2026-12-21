# AC-CFG-008

Covers: R-CFG-001
Kind: generated-test

```gherkin
Given a dmt_project.yml holding "name: shop" and "config-version: 1", and one bare line, with nothing after the colon, for each of version, profile, model-paths, fixture-paths, target-path, packages-install-path, vars, defaults, models, lint, quoting, on-apply-start and on-apply-end
When load_project is called on its directory
Then the result equals, in every field but project_dir, the result for a dmt_project.yml holding only "name: shop" and "config-version: 1"
```
