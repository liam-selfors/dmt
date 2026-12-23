# AC-CFG-001

Covers: R-CFG-001
Kind: generated-test

```gherkin
Given a directory with dmt_project.yml holding only "name: shop" and "config-version: 1"
When load_project is called on it, and on an empty directory
Then the first returns profile "shop", model_paths ["models"], fixture_paths ["fixtures"], target_path "target", defaults.enforcement "auto",
  defaults.strict_constraints false, defaults.constraint_validation "immediate" and an absolute project_dir; the second raises ConfigError
  whose message starts with "no dmt_project.yml found in"
```
