# AC-MAN-006

Covers: R-MAN-006
Kind: generated-test

```gherkin
Given copies of the file of the module under test (manifest_types.__file__, wherever the test runs) at <tmp>/a/gen/manifest-types/ with <tmp>/a/pyproject.toml declaring [project] name "biform-dmt" and version "9.9.9a1", and at <tmp>/b/gen/manifest-types/ with <tmp>/b/pyproject.toml declaring name "other" and version "1.0", each loaded under its own module name
When new_metadata() is called twice on the copy under a, and dmt_version() on each copy
Then both metadata have dmt_schema_version 1 and dmt_version "9.9.9a1", generated_at matches "^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$",
  and the two invocation_id values are different valid UUID4 strings
And the copy under a returns "9.9.9a1"; the copy under b returns importlib.metadata.version("biform-dmt") when that distribution is installed and "0+unknown" when it is not
And after the copy under a has returned "9.9.9a1", changing <tmp>/a/pyproject.toml to version "9.9.9a2" leaves its dmt_version() and new_metadata()["dmt_version"] at "9.9.9a1": the version is worked out once per process (#59)
And the text of the module under test has no match for the regular expression "\d+\.\d+\.\d+(a|b|rc)\d+"
```
