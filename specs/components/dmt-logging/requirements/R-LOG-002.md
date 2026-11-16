# R-LOG-002

**R-LOG-002** — In `json` format, `log` MUST write exactly one line per event to the stream: a JSON object shaped as `interface/data/LogRecord.md`. Field values that are not JSON-serializable MUST be written as their `str()`.
