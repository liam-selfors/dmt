# Model File Loader — Non-Functional Constraints

- **Third-party imports:** `PyYAML` only (safe loading: `yaml.compose`
  with `yaml.SafeLoader`, never constructing arbitrary Python objects).
- **Read-only.** Never writes files.
- **Scale.** Loading 2000 model files of 50 lines each completes in
  under 10 seconds.
