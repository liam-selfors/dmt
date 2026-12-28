# AC-DTASK-001

Covers: R-DTASK-001
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile (path to a temp file database) and one model file models/t.yml holding the entity t (schema main, column id integer, primary key [id]), so that plan has an entity to plan
When main runs ["plan", "--project-dir", dir, "--offline"], ["plan", "--project-dir=" + dir, "--offline"], ["plan", "--target"], ["plan", "--nope"], ["launch"], ["test", "--project-dir", dir, "--sample-size", "0"]
Then the first two return 0 and the rest return 3
```
