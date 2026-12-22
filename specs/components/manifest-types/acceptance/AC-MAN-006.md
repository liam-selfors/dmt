# AC-MAN-006

Covers: R-MAN-006
Kind: generated-test

```gherkin
Given the module loaded from this repository's gen/manifest-types, and copies of its file at <tmp>/a/gen/manifest-types/ with <tmp>/a/pyproject.toml declaring [project] name "biform-dmt" and version "9.9.9a1", and at <tmp>/b/gen/manifest-types/ with <tmp>/b/pyproject.toml declaring name "other" and version "1.0", each copy loaded under its own module name
When new_metadata() is called twice on the repository's module, and dmt_version() on each
Then both metadata have dmt_schema_version 1 and dmt_version equal to the [project] version of the repository's pyproject.toml (read by the test with tomllib), generated_at matches "^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$",
  and the two invocation_id values are different valid UUID4 strings
And the copy under a returns "9.9.9a1"; the copy under b returns importlib.metadata.version("biform-dmt") when that distribution is installed and "0+unknown" when it is not
And the text of the repository's module does not contain the repository's version
```
