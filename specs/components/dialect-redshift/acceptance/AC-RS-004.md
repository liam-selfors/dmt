# AC-RS-004

Covers: R-RS-004
Kind: generated-test

```gherkin
Given node core.t (columns id bigint, d date) with physical {"redshift": {"diststyle": "key", "distkey": "id", "sortkey": ["d", "id"], "backup": false}}, and options {"diststyle": "even", "distkey": "id"}, {"sortkey_style": "zigzag"}, {"colour": 1}
When create_table and validate_physical are called
Then the statement ends with ") DISTSTYLE KEY DISTKEY (id) COMPOUND SORTKEY (d, id) BACKUP NO" and the three invalid options each give one message (distkey requires diststyle key; sortkey_style; colour)
```
