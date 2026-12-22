# AC-COMP-026

Covers: R-COMP-021
Kind: generated-test

```gherkin
Given a project whose only model file models/h.yml holds "description: '{{ lipsum }}'" on an entity
When compile_project runs
Then it is not ok, the diagnostics hold exactly one E101, and its str() is "models/h.yml: error E101: 'lipsum' is undefined"
And str(Diagnostic("error", "E206", "m", "models/a.yml", 3, None)) is "models/a.yml:3: error E206: m"
And str(Diagnostic("warning", "W101", "m", None, None, None)) is "warning W101: m"
```
