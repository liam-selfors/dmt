# R-LOAD-004

**R-LOAD-004** — Parsing MUST use YAML 1.1 safe semantics (the values `yaml.safe_load` would produce) and MUST record `positions` and `scalar_texts` as defined in `interface/data/RawDocument.md`. A YAML syntax error MUST raise `LoadError` with the 1-based line of the problem and the parser's problem text.
