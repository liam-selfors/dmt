# AC-REG-001

Covers: R-REG-001
Kind: generated-test

```gherkin
Given fake dialect modules under <tmp>/gen/dialect-*/ whose dialect(variant, quoting, repo_root) returns a dict of its arguments and its slug
When get_dialect is called for "postgres", "synapse" and "fabric" with quoting True and repo_root <tmp>
Then the results come from dialect-postgres with variant None, and from dialect-tsql with variants "synapse" and "fabric", all with quoting True; and only those two dialect modules were loaded
```
