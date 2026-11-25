# AC-DTASK-012

Covers: R-DTASK-001
Kind: generated-test

```gherkin
Given the duckdb project of AC-DTASK-003 applied once, and a row ('shop/dev', '00000000-0000-0000-0000-000000000000', 'someone@host', TIMESTAMP '2020-01-01') inserted into main.dmt_deploy_lock (columns lock_name, invocation_id, holder, acquired_at)
When main(["apply", "--project-dir", dir]) runs, then main(["apply", "--project-dir", dir, "--break-lock"]), then main(["plan", "--project-dir", dir, "-s", "colour:red"]) and main(["plan", "--project-dir", dir, "--offl"])
Then the first apply returns 2, its stderr contains "someone@host" and run_results.json has command apply and status refused; the second apply returns 0 with status success; the two plans return 3
```
