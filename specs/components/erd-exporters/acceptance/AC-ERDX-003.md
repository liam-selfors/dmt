# AC-ERDX-003

Covers: R-ERDX-002
Kind: generated-test

The graph is AC-ERDX-001's (node ids `entity.shop.customer`, `entity.shop.orders`; edge id `entity.shop.orders|fk_orders_customer`). The layout is passed in, so `erd-layout` is not needed.

```gherkin
Given layout = {"positions": {"entity.shop.customer": {"x": 0, "y": 0, "w": 240, "h": 72}, "entity.shop.orders": {"x": 360, "y": 10, "w": 240, "h": 90}}, "routes": {"entity.shop.orders|fk_orders_customer": [[360, 55], [300, 55], [300, 36], [240, 36]]}, "width": 600, "height": 100}
When export(graph, "svg", layout=layout) is called
Then the output ends with "</svg>\n", xml.etree.ElementTree parses it, and its second line is exactly "<style>rect{fill:#fff;stroke:#333}text{font:12px sans-serif}.edge,.crowsfoot,.bar{fill:none;stroke:#555}</style>"
And the root width is "640", height "140" and viewBox "0 0 640 140"
And the customer node's rect has x "20", y "20", width "240", height "72"; its text elements, in order, are "customer" at (28, 40), "id bigint" at (28, 62) and "email string(320)" at (28, 80)
And the orders node's rect has x "380", y "30", width "240", height "90", and its last text is "amount decimal(10,2)" at (388, 108)
And the edge path's d is "M 380 75 L 320 75 L 320 56 L 260 56"
And the crowsfoot path's d is "M 368 75 L 380 81 M 368 75 L 380 75 M 368 75 L 380 69"
And the bar path's d is "M 268 50 L 268 62"
```
