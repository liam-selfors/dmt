# Type System — Non-Functional Constraints

- **Pure.** No I/O, no global state; every function is deterministic.
- **Standard library only.** No third-party imports.
- **Fast.** `parse_type` on a 200-character type text completes in under
  1 ms on a modern laptop (measured with `timeit` over 1000 calls).
