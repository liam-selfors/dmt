# AC-LOAD-003

Covers: R-LOAD-003
Kind: generated-test

```gherkin
Given a model file containing "version: 1\nentities:\n  - name: {{ var(\"prefix\") }}_customer" and a project with vars {"prefix": "dim"}, and a second file using {{ env_var(\"MISSING_X\") }}
When load_file is called on each
Then the first has data.entities[0].name "dim_customer"; the second raises LoadError whose path is the file and message mentions MISSING_X
```
