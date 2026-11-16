# AC-LOAD-005

Covers: R-LOAD-005
Kind: generated-test

```gherkin
Given a file whose line 4 repeats the key "name" inside one entity mapping, and an empty file
When load_file is called on each
Then the first raises LoadError with line 4 and message "duplicate key name"; the second returns data None
```
