# `Layout`

```json
{"direction": "LR", "column_mode": "keys",
 "positions": {"entity.shop.orders": {"x": 0, "y": 0, "w": 240, "h": 64, "layer": 0}},
 "routes": {"entity.shop.orders|fk_orders_customer": [[240, 32], [300, 32], [300, 120], [360, 120]]},
 "width": 600, "height": 400}
```

Geometry constants: node width 240; header 28; 18 per shown column;
bottom padding 8 (so `h = 36 + 18 * shown columns`); gap between layers
120; gap between nodes in a layer 40; gap between components 80. All
coordinates are integers, the top-left of the bounding box at (0, 0).
