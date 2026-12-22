# R-REV-008

**R-REV-008** — The text of every produced file MUST be written with the glossary's template escaping, applied to the whole text once it is serialized as YAML, since its values come from a catalog and not from the project author. (Escaping each value before serializing does not work: YAML quoting would change the escape itself, and Jinja renders the file before YAML reads it.) Rendering a produced file with `project-config` `render_text` and parsing it MUST give back every value exactly as the catalog had it.
