# AC-CFG-009

Covers: R-CFG-007
Kind: generated-test

```gherkin
Given a dmt_project.yml whose models mapping is {"shop": {"+tags": ["top"], off: {"+tags": ["a"]}, 2024: {"+tags": ["b"]}, "2025": {"+tags": ["c"]}}}, with off and 2024 written without quotes and "2025" with quotes
When load_project is called, then folder_config for package shop with each of "", "off", "2024" and "2025"
Then no call raises, and the tags are ["top"], ["top"], ["top"] and ["top", "c"]
```
