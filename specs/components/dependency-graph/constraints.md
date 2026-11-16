# Dependency Graph — Non-Functional Constraints

- **Standard library only.** Pure functions; inputs are never mutated.
- **Deterministic.** Every list result is in a fully specified order.
- **Scale.** `deploy_order` on 10 000 nodes and 30 000 foreign keys
  completes in under 2 seconds (iterative algorithms; no recursion
  depth limit can be hit).
