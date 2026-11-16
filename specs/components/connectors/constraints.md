# Connectors — Non-Functional Constraints

- **Lazy drivers.** Each driver is imported with `importlib.import_module`
  at `connect` time, so a missing optional driver affects only its
  adapter and tests may supply a fake module through `sys.modules`.
- **No secret in any message.** Errors and logs never contain credential
  values (they are registered with `dmt-logging` by `project-config`).
- **Timeouts.** Connecting honours the target's `connect_timeout`
  (seconds, default 30) where the driver supports one.
