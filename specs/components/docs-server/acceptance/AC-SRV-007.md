# AC-SRV-007

Covers: R-SRV-007
Kind: generated-test

```gherkin
Given run(dir, port=0) with serve_forever patched to raise KeyboardInterrupt and server_close patched to record calls
When run returns
Then the printed URL ends with ":<n>/" where n is a positive integer other than 0, and server_close was called once
```
