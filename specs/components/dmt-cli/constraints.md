# dmt CLI — Non-Functional Constraints

- **Loose coupling.** Task components are reached by loading their
  `main` by path (glossary "Dependency loading"), never through their
  other APIs, so no verb change can break this component.
- **Standard library only.**
