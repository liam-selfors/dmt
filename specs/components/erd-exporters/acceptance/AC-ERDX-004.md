# AC-ERDX-004

Covers: R-ERDX-003
Kind: generated-test

```gherkin
Given a node named "a_b" described "x < y & \"z\" 'q'"
When export is called with svg, dot and dbml
Then the svg and dot outputs parse or contain "&lt;", "&amp;" and "&quot;" and no raw "<y", and dbml contains "\\'q\\'"; and export(graph, "png") raises ValueError
```
