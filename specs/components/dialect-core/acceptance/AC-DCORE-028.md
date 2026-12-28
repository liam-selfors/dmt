# AC-DCORE-028

Covers: R-DCORE-020
Kind: generated-test

Every column is nullable, with `column_default` null unless given.

```gherkin
Given rows for table shop.item with the columns, in this order, id (integer), "Ref" (integer), REF (integer), "unit price" (integer), ip ("inet"), big ("numeric(50,2)"), place ("geography"), twice ("integer", generated "(id * 2)"), mood ("shop.mood", enum_labels ["ok"]) and empty_mood ("shop.nothing", enum_labels [])
When BaseDialect().build_catalog(rows) runs
Then table.shop.item has all ten columns, and meta.unmodelled is exactly
  [{"kind": "column", "name": "REF", "reason": "its name differs only in case from Ref"},
   {"kind": "column", "name": "unit price", "reason": "its name can't be used in a model"},
   {"kind": "column", "name": "ip", "reason": "type inet can't be modelled yet"},
   {"kind": "column", "name": "big", "reason": "type numeric(50,2) can't be modelled yet"},
   {"kind": "column", "name": "place", "reason": "type geography can't be modelled yet"},
   {"kind": "column", "name": "twice", "reason": "a generated column can't be modelled yet"},
   {"kind": "column", "name": "empty_mood", "reason": "type shop.nothing can't be modelled yet"}]
Given rows for the tables shop.ok (column id integer), "my-shop".t (column id integer), shop."Order Line" (column id integer) and shop.only (one column, ip "inet")
When BaseDialect().build_catalog(rows) runs
Then shop.ok has no meta key unmodelled, the nodes of "my-shop".t and shop."Order Line" have [{"kind": "table", "name": "t", "reason": "its schema's name can't be written in a model file"}] and [{"kind": "table", "name": "Order Line", "reason": "its name can't be used in a model"}], and shop.only has the table entry {"kind": "table", "name": "only", "reason": "none of its columns can be modelled"} followed by the column entry for ip
```
