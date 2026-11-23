# Server-rendered markup

`index.html` carries the tables and filters already rendered, so the
page reads without JavaScript; `static/page.js` takes them over. Every
cell and attribute text is HTML-escaped with `html.escape(str(v),
quote=True)` (`None` → `""`).

- **Counts** (header): `<span class="dmt-counts">E entities, S sources, R relationships</span>`: graph nodes with `resource_type` `entity`, with `source`, and graph edges.
- **Filters** (`#dmt-filters`), groups in this order: Schema/`schemas` (graph `schemas`), Subject area/`subjectAreas` (graph `subject_areas`), Tag/`tags` (sorted distinct node tags), Package/`packages` (graph `packages`); each `<div class="dmt-filter-group" data-filter-group="<key>"><h3><label></h3>` + per value `<label><input type="checkbox" data-filter="<key>" value="<v>"> <v></label>` + `</div>`. With a plan, then `<div class="dmt-filter-group"><label><input type="checkbox" data-filter="changedOnly" value="1"> changed only</label></div>`.
- **Tabs**: `<button class="dmt-tab-header[ active]" data-tab="<id>"><label></button>` for `tab-diagram`/Diagram (the only `active` one), `tab-dictionary`/Dictionary, `tab-constraints`/Constraints and, with a plan, `tab-changes`/Changes. Only `tab-diagram`'s section lacks `hidden`.
- **Dictionary** (`<tbody id="dmt-dictionary-body">`): per graph node in order, per column in order, `<tr>` with `<td>` cells: node id, column name, type, `yes`/`no` (nullable), keys (`PK`, `FK`, `UK` that apply, in that order, space-separated), classification or `""`, description or `""`.
- **Constraints** (`<tbody>` of `#dmt-constraints`): per manifest entity by sorted unique id: its primary key, unique keys, foreign keys, checks, each a `<tr>` with cells: unique id, constraint name, kind (`primary_key`, `unique`, `foreign_key`, `check`), columns joined by `", "` (a check's expression), target (a foreign key's `ref_unique_id`, else `""`), mode (`plan.enforcement[uid][name]` with a plan, `-` when absent or without a plan).
- **Changes** (`<tbody id="dmt-changes-body">`, with a plan): per step, numbered from 1, `<tr><td>i</td><td>classification</td><td>description</td><td><pre>sql</pre></td></tr>`.
