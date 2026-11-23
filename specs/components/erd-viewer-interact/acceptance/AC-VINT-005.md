# AC-VINT-005

Covers: R-VINT-002
Kind: generated-test

Node `orders` (schema core, package shop, description "", columns id bigint nullable false pk; customer_id bigint nullable false fk; note text nullable true classification "pii"; dbt models ["stg_orders"]) in a graph with nodes customer and line and edges fk_orders_customer orders → customer (mode "test") and fk_line_orders line → orders (mode null).

```gherkin
Given the asset run through asset_runner
When detailHtml(orders, graph) is called
Then it equals "<h2>orders</h2><p class=\"dmt-sub\">core · shop</p><table class=\"dmt-cols\"><tr><th>column</th><th>type</th><th>nullable</th><th>keys</th><th>classification</th></tr><tr><td>id</td><td>bigint</td><td>no</td><td>PK</td><td></td></tr><tr><td>customer_id</td><td>bigint</td><td>no</td><td>FK</td><td></td></tr><tr><td>note</td><td>text</td><td>yes</td><td></td><td>pii</td></tr></table><h3>References</h3><ul><li>fk_orders_customer → customer (test)</li></ul><h3>Referenced by</h3><ul><li>fk_line_orders ← line (-)</li></ul><h3>dbt</h3><ul><li>stg_orders</li></ul>"
And for a node named "<script>" described "a & b" with no columns, edges or models, the result contains "<h2>&lt;script&gt;</h2>" and "<p>a &amp; b</p>", no "<script>" and no "<h3>"

When resultsHtml([{id: "c", score: 100, match: "name", column: null}, {id: "o", score: 40, match: "column", column: "c_id"}], g) is called with g holding nodes c (name "cust<") and o (name "orders")
Then it returns "<li class=\"dmt-result\" data-id=\"c\">cust&lt;</li><li class=\"dmt-result\" data-id=\"o\">orders <small>c_id</small></li>"
```
