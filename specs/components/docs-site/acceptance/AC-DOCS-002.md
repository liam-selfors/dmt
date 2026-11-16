# AC-DOCS-002

Covers: R-DOCS-002
Kind: generated-test

```gherkin
Given an entity described "</script><script>alert(1)</script>" and a title "A & B"
When generate is called
Then index.html contains exactly as many "</script" occurrences as it has script elements, contains "</script>" in the embedded data, and the title renders as "A &amp; B"
```
