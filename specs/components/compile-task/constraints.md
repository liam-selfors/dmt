# Compile Task — Non-Functional Constraints

- **No warehouse access.** No verb here opens a connection.
- **Output streams.** Command results go to stdout, log events to stderr
  (`dmt-logging`), so `dmt ls --output json` and `dmt schema` can be
  piped.
- **Standard library** `argparse` for parsing.
