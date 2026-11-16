# AC-CONN-002

Covers: R-CONN-002
Kind: generated-test

```gherkin
Given a fake module psycopg in sys.modules whose connect raises an error containing "pw-Secret-55" twice then succeeds, a postgres target with connect_retries 2 and password "pw-Secret-55" registered as a secret, and time.sleep patched to record waits
When connect is called, and again with a fake that always fails
Then the first succeeds after waits [1, 2]; the second raises ConnectionFailed whose message does not contain "pw-Secret-55"
```
