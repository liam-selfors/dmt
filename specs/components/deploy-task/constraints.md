# Deploy Task — Non-Functional Constraints

- **Connections are always closed**, on success and on error.
- **Nothing secret is printed**; `debug` prints the target with every
  secret key's value replaced by `***`.
- **Output streams** as in `compile-task`: results to stdout, logs to
  stderr.
