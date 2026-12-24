# AC-MAN-009

Covers: R-MAN-009
Kind: generated-test

```gherkin
Given a manifest with entity t whose column a has default "gen_random_uuid()" and default_sql true, and whose column b has default "0" and default_sql false
When manifest_to_dict runs and its result is read back with manifest_from_dict
Then the dict's column a has "default_sql": true, column b has no "default_sql" key, and the manifest read back equals the original
And node_checksum of the same node with column a's default_sql set to false equals the checksum computed from a dict that has no default_sql key anywhere
And manifest_from_dict of that dict with column a's "default_sql" key removed gives column a default_sql false
And a column c with default_printed "('5'::numeric / (2)::numeric)" round-trips with that value, column b's dict has no "default_printed" key, and a dict without the key reads default_printed None
```
