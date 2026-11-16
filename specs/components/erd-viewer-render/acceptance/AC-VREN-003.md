# AC-VREN-003

Covers: R-VREN-002
Kind: generated-test

```gherkin
Given a node named "a<b" with columns id (pk) and x (fk) and an edge with a 4-point route
When nodeSvg(node, {x: 0, y: 0, w: 240, h: 72}, "all") and edgeSvg(edge, route) are evaluated in node and wrapped in <svg xmlns="http://www.w3.org/2000/svg">...</svg>
Then python xml.etree.ElementTree parses both, the node text contains "a<b" (escaped in source as &lt;), and the edge group has data-id equal to the edge id
```
