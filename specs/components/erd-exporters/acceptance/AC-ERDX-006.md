# AC-ERDX-006

Covers: R-ERDX-002
Kind: generated-test

A vertical route, so the markers' direction terms are exercised. The graph is AC-ERDX-001's; the layout is passed in.

```gherkin
Given layout = {"positions": {"entity.shop.customer": {"x": 0, "y": 0, "w": 240, "h": 72}, "entity.shop.orders": {"x": 0, "y": 192, "w": 240, "h": 90}}, "routes": {"entity.shop.orders|fk_orders_customer": [[120, 200], [120, 160], [120, 90]]}, "width": 240, "height": 282}
When export(graph, "svg", layout=layout) is called
Then the edge path's d is "M 140 220 L 140 180 L 140 110"
And the crowsfoot path's d is "M 140 208 L 146 220 M 140 208 L 140 220 M 140 208 L 134 220"
And the bar path's d is "M 134 118 L 146 118"
```
