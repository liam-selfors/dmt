# AC-CTASK-008

Covers: R-CTASK-008
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile and an entity without primary key or description
When main(["lint", "--project-dir", dir]) runs, and with lint config {"rules": {"require-primary-key": "warn", "require-description": "off"}} in dmt_project.yml
Then the first returns 1 and prints lines for require-primary-key and require-description; the second returns 0
```
