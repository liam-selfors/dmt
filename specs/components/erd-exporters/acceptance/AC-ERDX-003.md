# AC-ERDX-003

Covers: R-ERDX-002
Kind: generated-test

The graph is AC-ERDX-001's (node ids `entity.shop.customer`, `entity.shop.orders`; edge id `entity.shop.orders|fk_orders_customer`). The layout is passed in, so `erd-layout` is not needed.

```gherkin
Given layout = {"positions": {"entity.shop.customer": {"x": 0, "y": 0, "w": 240, "h": 72}, "entity.shop.orders": {"x": 360, "y": 10, "w": 240, "h": 90}}, "routes": {"entity.shop.orders|fk_orders_customer": [[360, 55], [300, 55], [300, 36], [240, 36]]}, "width": 600, "height": 100}
When export(graph, "svg", layout=layout) is called
Then xml.etree.ElementTree parses it; the root width is "640", height "140" and viewBox "0 0 640 140"
And there are 2 g elements of class node; the customer node's rect has x "20", y "20", width "240", height "72" and the orders node's rect has x "380", y "30", width "240", height "90"
And there is 1 path of class edge whose d is "M 380 75 L 320 75 L 320 56 L 260 56"
```
