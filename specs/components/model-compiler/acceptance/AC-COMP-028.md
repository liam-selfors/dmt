# AC-COMP-028

Covers: R-COMP-016
Kind: generated-test

```gherkin
Given a model file read with model-file-loader's load_file whose entity t has columns with the YAML defaults 0, 0.10, 010, 1e-7, TRUE, false, yes and 1_000 (each unquoted)
When compile_documents runs
Then the manifest columns' defaults are "0", "0.10", "010", "1e-7", "true" and "false", each with default_sql false
And the column with yes gives E215 whose message contains "which YAML reads as a boolean; quote it", and the column with 1_000 gives E215
```
