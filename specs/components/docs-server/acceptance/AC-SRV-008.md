# AC-SRV-008

Covers: R-SRV-007
Kind: generated-test

```gherkin
Given a directory with index.html, and a child Python process running run(dir, port=0) with stdout piped (not a terminal)
When the parent reads the first stdout line while the child is still serving, then terminates the child; and separately run(dir, port=0) is called in-process without open_browser, with serve_forever raising KeyboardInterrupt and webbrowser.open recorded
Then the parent receives "Serving docs at http://127.0.0.1:<port>/" within 5 seconds, and webbrowser.open was not called
```
