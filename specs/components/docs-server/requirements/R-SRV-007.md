# R-SRV-007

**R-SRV-007** — `run` MUST print the URL with the port actually bound (so `port=0` prints the chosen port), flushing stdout immediately so the line is visible while serving, MUST open a browser only when `open_browser` is true (default false), and MUST close the server socket before returning.
