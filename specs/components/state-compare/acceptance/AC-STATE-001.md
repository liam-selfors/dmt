# AC-STATE-001

Covers: R-STATE-001
Kind: generated-test

```gherkin
Given a previous manifest with nodes a, b, c and a current one with a (identical), b (one column description changed, original_file_path also changed) and d
When compare is called
Then new is ("entity.s.d",), modified ("entity.s.b",), removed ("entity.s.c",), unchanged ("entity.s.a",)
```
