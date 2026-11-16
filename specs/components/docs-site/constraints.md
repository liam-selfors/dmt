# Docs Site — Non-Functional Constraints

- **Self-contained.** `index.html` loads no external resource (no CDN,
  fonts or network calls); it works from `file://`.
- **Safe embedding.** Embedded JSON escapes `<` as `<` so no
  manifest text can close the `<script>` element; all text inserted
  into the page is escaped.
- **Standard library only** (Python side). Page script is plain ES2020.
- **Size.** A 2000-entity model produces an `index.html` under 25 MB.
