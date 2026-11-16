# AC-DBTI-002

Covers: R-DBTI-002
Kind: generated-test

```gherkin
Given a missing path, a file with "{", and a manifest with dbt_schema_version ".../manifest/v9.json"
When read_dbt_manifest is called on each
Then each raises DbtImportError
```
