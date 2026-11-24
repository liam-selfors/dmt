# Dialect Core — Non-Functional Constraints

- **Pure.** No I/O. Every method returns SQL text or data; nothing is executed.
- **Third-party imports:** none besides the dependencies loaded per the
  glossary's "Dependency loading".
- **Injection-safe.** Every identifier passes through `quote_identifier`
  and every string value through the `string_literal` hook; no user text is
  interpolated raw except check expressions and defaults, which the
  compiler has already validated.
- **Subclassable.** Every renderer is an overridable method; renderers
  build on the hooks of `DialectProtocol.md` so a subclass changes one
  hook instead of copying a renderer.
