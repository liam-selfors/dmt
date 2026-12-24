# AC-LOAD-007

Covers: R-LOAD-004
Kind: generated-test

```gherkin
Given a file with lines "version: 1", "entities:", "  - name: t", "    columns:", "      - {name: a, type: integer, default: 010}", "      - {name: b, type: decimal(5,2), default: 0.10}", "      - {name: c, type: boolean, default: yes}", "      - {name: d, type: string, default: '7'}"
When load_file is called
Then data has the defaults 8, 0.1, True and "7", and scalar_texts is exactly {"/version": "1", "/entities/0/columns/0/default": "010", "/entities/0/columns/1/default": "0.10", "/entities/0/columns/2/default": "yes"}
```
