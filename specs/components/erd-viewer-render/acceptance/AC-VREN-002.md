# AC-VREN-002

Covers: R-VREN-001
Kind: generated-test

```gherkin
Given the evaluated script
When crowFoot(100, 50, "right", "many", false) and crowFoot(100, 50, "left", "one", true) are called
Then both return non-empty strings starting with "M"; the first contains three line segments reaching x = 112; the second contains an "A" arc command
```
