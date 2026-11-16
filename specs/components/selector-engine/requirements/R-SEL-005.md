# R-SEL-005

**R-SEL-005** — `select` MUST raise `SelectorError` with a message naming the offending atom for: an unknown method; an empty value; a `state` value other than `new` or `modified`; a `resource_type` value other than `entity` or `source`; a malformed operator (e.g. `++a`, `a++`, `@+a`, `+@a`); and any `state:` atom when `previous` is `None` (message `state selection requires --state`).
