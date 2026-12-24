# AC-COMP-031

Covers: R-COMP-016
Kind: generated-test

```gherkin
Given a model file read with model-file-loader's load_file whose entity t has columns with the unquoted YAML defaults 010, -007, 00.5, 0, 0.5 and null
When compile_documents runs
Then the columns with 010, -007 and 00.5 each give E215 whose message contains "whose leading zero YAML may read as octal" and, for 010, "write it without the zero (10)"
And the columns with 0 and 0.5 compile with defaults "0" and "0.5", and the column with null compiles with default None and default_sql false, giving no diagnostic
```
