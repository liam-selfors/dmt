# AC-LOAD-001

Covers: R-LOAD-001
Kind: generated-test

```gherkin
Given a minimal project "shop" and files models/b.yml, models/a.yaml, models/sub/c.yml, models/notes.txt, models/.hidden/d.yml
When discover is called
Then it returns refs for a.yaml, b.yml, sub/c.yml in that order, all with package "shop",
  with rel_path "models/a.yaml" and the c.yml ref having rel_dir "sub"
```
