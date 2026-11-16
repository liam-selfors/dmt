# R-LOAD-006

**R-LOAD-006** — `line_of(doc, pointer)` MUST return `doc.positions.get(pointer)`, and when the pointer is absent, the line of its longest ancestor pointer present, else `None`.
