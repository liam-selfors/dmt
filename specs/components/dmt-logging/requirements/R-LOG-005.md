# R-LOG-005

**R-LOG-005** — Every value passed to `register_secret` that is at least 4 characters long MUST be replaced by `***` everywhere it occurs in every line written to the stream and the file, including inside `msg` and field values, and in the return value of `redact`. Shorter values and empty strings MUST be ignored. Longer secrets MUST be replaced before shorter ones so a secret containing another is fully removed.
