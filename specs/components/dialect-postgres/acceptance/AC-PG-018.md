# AC-PG-018

Covers: R-PG-013
Kind: generated-test

```gherkin
Given DMT_TEST_POSTGRES_DSN (skipped when unset), a fresh schema s, table s.t (id bigint, label text) created from create_table, and a table s.victim (id int)
When create_index runs for index ix_m on [label] with postgres {"method": "btree (label); drop table victim; --", "opclass": [null]}, and for ix_o on [label] with postgres {"method": "gin", "opclass": ["gin_trgm_ops); drop table victim; --"]}
Then they return exactly ['CREATE INDEX ix_m ON s.t USING "btree (label); drop table victim; --" (label)'] and ['CREATE INDEX ix_o ON s.t USING gin (label "gin_trgm_ops); drop table victim; --")'] (with s the fresh schema's name), executing each statement raises a database error, and s.victim still exists afterwards
And create_index of ix_q on [label] with postgres {"method": "gin", "opclass": ["My Ext.gin_trgm_ops"]} contains "USING gin (label \"My Ext\".gin_trgm_ops)", and of ix_p on [label] with postgres {"method": "btree", "opclass": ["text_pattern_ops"]} contains "USING btree (label text_pattern_ops)"
```
