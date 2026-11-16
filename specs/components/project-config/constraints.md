# Project Config — Non-Functional Constraints

- **Third-party imports:** `PyYAML` (`yaml.safe_load` only, never
  `yaml.load`), `Jinja2` (a `jinja2.Environment` with
  `undefined=jinja2.StrictUndefined` and autoescape off).
- **No network, no writes.** Reads files and environment only.
- **Secrets never echo.** No `ConfigError` message contains a
  credential value.
