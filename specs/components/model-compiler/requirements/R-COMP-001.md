# R-COMP-001

**R-COMP-001** — Every `RawDocument` MUST first be checked with `model-schema`'s `validate`; each issue becomes an `E102` error at `line_of(doc, issue.pointer)` with the issue message. A document with any `E102` contributes nothing further to the compile, but other documents are still compiled.
