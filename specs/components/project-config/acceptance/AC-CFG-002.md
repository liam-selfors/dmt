# AC-CFG-002

Covers: R-CFG-002
Kind: generated-test

```gherkin
Given seven dmt_project.yml files: one with invalid YAML "name: [", one with config-version 2, one missing name,
  one with name "9bad", one with an extra key "colour: red", one with defaults.enforcement "sometimes", one with defaults.constraint_validation "later"
When load_project is called on each
Then each raises ConfigError whose path ends with "dmt_project.yml" and whose message mentions, respectively,
  the YAML problem, "config-version", "name", "name", "colour", "enforcement" and "constraint_validation"
```
