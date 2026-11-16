# AC-CFG-007

Covers: R-CFG-007
Kind: generated-test

```gherkin
Given a minimal project "shop" whose dmt_project.yml also has models {"shop": {"+tags": ["a"], "+schema": "core", "finance": {"+tags": ["b", "a"], "+schema": "fin", "+meta": {"x": 1}, "ledger": {"+meta": {"y": 2}}}}}
When folder_config is called for package "shop" with rel_dir "", "finance", "finance/ledger" and "other", and with a "+colour" key present
Then the results are {"tags": ["a"], "schema": "core"}, {"tags": ["a", "b"], "schema": "fin", "meta": {"x": 1}},
  {"tags": ["a", "b"], "schema": "fin", "meta": {"x": 1, "y": 2}} and {"tags": ["a"], "schema": "core"};
  the "+colour" case raises ConfigError naming it
```
