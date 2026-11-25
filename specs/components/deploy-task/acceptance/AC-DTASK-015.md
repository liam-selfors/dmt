# AC-DTASK-015

Covers: R-DTASK-005
Kind: generated-test

```gherkin
Given the project of AC-DTASK-003 with "defaults:\n  audit_schema: ops\n" appended to dmt_project.yml
When main(["apply", "--project-dir", dir]) and then main(["unlock", "--project-dir", dir]) run
Then apply returns 0, the database has tables ops.dmt_audit and ops.dmt_deploy_lock and no dmt_audit in main, and unlock returns 0 and prints "Released 0 lock(s)"
```
