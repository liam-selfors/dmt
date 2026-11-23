# Asset `static/page.js`

Kind `javascript`. The docs page's own script: tabs, the dictionary
filter and the export button. No export changes its arguments.

```
export function rowsHidden(rows, text)
export function tabState(tabIds, clicked)
export function init(document)
```

- `rowsHidden(rows, text)`: `rows` is a list of rows, each a list of
  cell texts. With `t` = `text` trimmed and lower-cased, returns one
  boolean per row: `false` when `t` is empty or some cell's lower-cased
  text contains `t`, else `true`.
- `tabState(tabIds, clicked)`: `{"active": {<id>: bool}, "hidden":
  {<id>: bool}}` over `tabIds`; the active tab is `clicked`, or the
  first id when `clicked` is not in `tabIds`; `active` is true and
  `hidden` false for it alone.
- `init(document)`: a click on a `.dmt-tab-header` applies `tabState`
  of the headers' `data-tab` ids and the clicked one (toggling the
  header class `active` and each `#<id>` section's `hidden`); input on
  `#dmt-dictionary-filter` sets each `#dmt-dictionary-body` row's
  `hidden` from `rowsHidden` of the rows' cell texts; a click on
  `#dmt-export` dispatches `CustomEvent("dmt:export")` on `document`.
  `init` holds no decision of its own.
