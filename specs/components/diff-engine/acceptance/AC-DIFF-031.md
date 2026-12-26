# AC-DIFF-031

Covers: R-DIFF-018
Kind: generated-test

```gherkin
Given a BaseDialect with capabilities.indexes true, catalog table core.t with indexes ix_a on [label] postgres {"method": "gin", "opclass": ["gin_trgm_ops"]}, ix_b on [id] postgres None and ix_c on [label] postgres {"method": "btree", "opclass": [null]}
And desired indexes ix_a on [label] postgres {"method": "GIN", "opclass": ["gin_trgm_ops"]}, ix_b on [id] postgres {"method": "btree", "opclass": [null]}, and ix_c on [label] postgres {"method": "gist", "opclass": ["gist_trgm_ops"]}
When diff is called
Then the only index changes are drop_index ix_c and add_index ix_c, whose detail has "rebuild": "index"
```
