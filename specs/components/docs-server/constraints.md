# Docs Server — Non-Functional Constraints

- **Standard library only** (`http.server`, `threading`, `webbrowser`).
- **Read-only and contained.** Only `GET` and `HEAD`; no path outside the
  directory is ever served; no directory listings.
- **Loopback by default.** Binding another host is an explicit choice.
