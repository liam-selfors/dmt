# AC-SRV-004

Covers: R-SRV-004
Kind: generated-test

```gherkin
Given run patched so serve_forever raises KeyboardInterrupt immediately and webbrowser.open recorded
When run(dir, port=0, open_browser=True) is called
Then it returns, stdout contains "Serving docs at http://127.0.0.1:", and webbrowser.open was called with that URL
```
