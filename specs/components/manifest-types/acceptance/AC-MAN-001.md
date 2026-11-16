# AC-MAN-001

Covers: R-MAN-001
Kind: generated-test

```gherkin
Given a Manifest with two Nodes, one with a primary_key, a ForeignKey, a Check, an Index, a Grant, a Column with accepted_values ["a","b"] and meta {"x": 1}
When manifest_from_dict(manifest_to_dict(m)) is called
Then the result equals m, its nodes are Node instances and its foreign key is a ForeignKey instance,
  and json.dumps(manifest_to_dict(m)) succeeds
```
