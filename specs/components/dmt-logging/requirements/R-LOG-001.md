# R-LOG-001

**R-LOG-001** — The output format MUST be the `fmt` argument of the most recent `configure` call when it is not `None`, else the value of `VAR-DMT-LOG-FORMAT` read at `configure` time when it is `text` or `json`, else `text`. `configure` MUST raise `ValueError` for a `fmt` other than `text`, `json` or `None`, and for an unknown `level`.
