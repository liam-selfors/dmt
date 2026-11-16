# R-DOCS-003

**R-DOCS-003** — `page_script()` MUST, on `DOMContentLoaded`, parse `#dmt-data`, call `DMT.createViewer` and `DMT.createExplorer` with the page elements, render the dictionary, constraints and (when present) changes tables, filter the dictionary by its filter box, switch tabs by clicking their headers, and switch layouts with `viewer.setLayout` when the column mode changes.
