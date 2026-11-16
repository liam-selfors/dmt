# AC-CFG-005

Covers: R-CFG-005
Kind: generated-test

```gherkin
Given a minimal project "shop" and, in the project directory, a profiles.yml with profile shop: target dev, outputs dev (type duckdb, schema main, path "dev.duckdb") and prod (type postgres, schema core, dbname dw, host h, password pw)
When load_target is called with no target, with target="prod", with DMT_TARGET=prod set and no target, and with target="qa"
Then the results have target_name dev with credentials {"path": "dev.duckdb"} and threads 4; prod with database "dw";
  prod; and the last raises ConfigError mentioning "qa"; a profile with type "mysql" raises ConfigError listing "duckdb"
```
