# Site page

`<out_dir>/index.html`: `<!DOCTYPE html>`, `<title>` = `title` or
`<project_name> data model`, an inline `<style>` with
`erd-viewer-render` `stylesheet()` and the page's own CSS, and the body:

- header: title, `project_name`, target, `metadata.generated_at`, counts
  of entities, sources and relationships;
- left sidebar: search box (`#dmt-search`), result list
  (`#dmt-results`), filters (`#dmt-filters`: schema, subject area, tag,
  package checkboxes, and "changed only" when a plan is given), column
  mode selector (`#dmt-column-mode`: keys, all, none);
- tabs (`#tab-diagram`, `#tab-dictionary`, `#tab-constraints`, and
  `#tab-changes` only with a plan): the ERD viewer container
  (`#dmt-erd`); a dictionary table of every column (entity, column,
  type, nullable, keys, classification, description) with a filter box;
  a constraints table (entity, constraint, kind, columns, target, mode);
  the plan steps table (index, classification, description, SQL);
- right panel `#dmt-detail` for entity details.

Inline `<script type="application/json" id="dmt-data">` holds
`{"graph": <ErdGraph>, "layouts": {"keys": ..., "all": ..., "none": ...},
"plan": <plan or null>, "project": {...}}`, followed by inline scripts:
`erd-viewer-render` `script()`, `erd-viewer-interact` `script()` and
`page_script()`, which reads `#dmt-data`, creates the viewer and
explorer, renders the tables and switches tabs and layouts.

`<out_dir>/graph.json` holds the same data object (pretty-printed).
