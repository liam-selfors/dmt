# AC-CFG-011

Covers: R-CFG-008
Kind: generated-test

```gherkin
Given a dmt_project.yml with postgres: {extensions: [pg_trgm, {name: postgis, schema: ext}]}
When load_project runs
Then its postgres is {"extensions": [{"name": "pg_trgm", "schema": null}, {"name": "postgis", "schema": "ext"}]}, and a project file without postgres gives {"extensions": []}
And each of postgres: [pg_trgm], postgres: {extension: [x]}, postgres: {extensions: [{schema: ext}]}, postgres: {extensions: [""]} and postgres: {extensions: [a, A]} raises ConfigError whose message contains "dmt_project.yml"
```
