# AC-CFG-004

Covers: R-CFG-004
Kind: generated-test

```gherkin
Given HOME pointing at a temp dir whose .dbt/ holds profiles.yml, an empty project dir, and DMT_PROFILES_DIR unset
When find_profiles_dir is called with no profiles_dir, then after creating <HOME>/.dmt/profiles.yml, then with profiles_dir=<empty dir>
Then it returns <HOME>/.dbt, then <HOME>/.dmt, then raises ConfigError
```
