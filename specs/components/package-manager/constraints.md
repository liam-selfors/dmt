# Package Manager — Non-Functional Constraints

- **Third-party imports:** `PyYAML` only: `yaml.safe_load` to read and
  `yaml.safe_dump(..., sort_keys=False)` to write; never a hand-written
  YAML parser. Git is run as the `git` executable via
  `subprocess.run` with an argument list (never a shell string) and a
  300-second timeout per command.
- **No credential leaks.** Any URL appearing in an error message has its
  userinfo (`user:password@`) removed.
- **Atomic install.** Packages are first assembled in a temporary
  directory next to the install path, which then replaces the install
  path; a failed install leaves the previous install directory intact.
