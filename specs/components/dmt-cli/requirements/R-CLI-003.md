# R-CLI-003

**R-CLI-003** — A component that cannot be loaded MUST make `main` print `dmt: cannot load <slug>: <reason>` to stderr and return 3; when neither the flat module nor the package exists, `<reason>` is `no module <module> in <tool_root>/gen/<slug>` (`<module>` the slug with `-` as `_`).
