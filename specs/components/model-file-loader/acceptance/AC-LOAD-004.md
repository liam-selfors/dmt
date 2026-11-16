# AC-LOAD-004

Covers: R-LOAD-004
Kind: generated-test

```gherkin
Given a file with lines "version: 1", "entities:", "  - name: customer", "    columns:", "      - name: id", "        type: bigint"
When load_file is called; and on a file containing "entities: [unclosed"
Then positions["/version"] is 1, positions["/entities/0/name"] is 3, positions["/entities/0/columns/0/type"] is 6 and positions[""] is 1;
  the second raises LoadError with a line number
```
