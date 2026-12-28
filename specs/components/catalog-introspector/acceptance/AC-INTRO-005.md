# AC-INTRO-005

Covers: R-INTRO-004
Kind: generated-test

```gherkin
Given a fake connection whose query raises AssertionError, and a fake dialect whose introspection_queries and build_catalog raise AssertionError
When introspect(connection, dialect, []) is called
Then it returns a manifest-types Manifest with nodes {}, project_name None and metadata whose dmt_schema_version is 1
```
