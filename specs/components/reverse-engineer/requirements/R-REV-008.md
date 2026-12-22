# R-REV-008

**R-REV-008** — Every string value a produced file holds (names, descriptions, types, defaults, expressions, references and the rest) MUST be written with the glossary's template escaping, since it comes from a catalog and not from the project author. Rendering a produced file with `project-config` `render_text` and parsing it MUST give back every value exactly as the catalog had it.
