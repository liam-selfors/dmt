# AC-LOAD-002

Covers: R-LOAD-002
Kind: generated-test

```gherkin
Given a minimal project "shop" with models/a.yml, a minimal project "core_dims" at dmt_packages/core_dims/ with dmt_packages/core_dims/models/date.yml, and dmt_packages/junk/ with no dmt_project.yml
When discover is called; and again after adding a minimal project "core_dims" at dmt_packages/other/
Then the first result ends with a ref of package "core_dims" for models/date.yml and nothing from junk; the second raises LoadError
```
