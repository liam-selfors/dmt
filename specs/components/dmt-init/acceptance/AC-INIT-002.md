# AC-INIT-002

Covers: R-INIT-002
Kind: generated-test

```gherkin
Given an empty temp directory
When scaffold("shop", <tmp>/shop) is called and every created YAML file is loaded with yaml.safe_load
Then it returns [".gitignore", "README.md", "dmt_project.yml", "models/example.yml", "profiles.yml"], dmt_project.yml has name shop and config-version 1, profiles.yml has shop.outputs.dev.type duckdb with schema main,
  and models/example.yml declares customer and orders with orders.customer_id referencing ref('customer')
```
