# R-LOG-004

**R-LOG-004** — `log` MUST drop events whose level is below the configured level, in the order `debug` < `info` < `warn` < `error`. When `log_path` is set, every event at any level MUST additionally be appended to that file in `json` format regardless of the stream format, creating parent directories as needed.
