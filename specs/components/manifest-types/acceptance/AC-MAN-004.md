# AC-MAN-004

Covers: R-MAN-004
Kind: generated-test

```gherkin
Given node A, node B equal to A except original_file_path, and node C equal to A except one column description
When node_checksum is called on each
Then A and B checksums are equal, C differs, and every checksum matches "^sha256:[0-9a-f]{64}$"
```
