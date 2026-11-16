# dmt Logging — Non-Functional Constraints

- **Standard library only.**
- **Never raises from `log`.** A failure to write to the file sink is
  swallowed after one warning event on the stream; logging must never
  break a deployment.
- **Redaction cost.** With 20 registered secrets, `redact` on a 10 KB
  string completes in under 2 ms (measured with `timeit`).
