# AC-ERDX-004

Covers: R-ERDX-003
Kind: generated-test

```gherkin
Given a graph with one node id "entity.shop.a_b" named "a_b" in schema core, one column id bigint pk, described "x < y & \"z\" 'q'", no edges
And layout = {"positions": {"entity.shop.a_b": {"x": 0, "y": 0, "w": 240, "h": 54}}, "routes": {}, "width": 240, "height": 54}
When export is called with svg (layout=layout), dot and dbml
Then the svg and dot outputs contain "&lt;", "&amp;" and "&quot;" and no raw "<y", and the svg parses with xml.etree.ElementTree; dbml contains "\\'q\\'"; and export(graph, "png") raises ValueError
```
