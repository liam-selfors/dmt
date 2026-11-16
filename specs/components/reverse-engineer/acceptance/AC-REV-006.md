# AC-REV-006

Covers: R-REV-006
Kind: generated-test

```gherkin
Given a catalog with two tables, keys, a foreign key, a check and an index
When to_model_files is called
Then model-schema validate returns [] for each file loaded with yaml.safe_load
```
