# AC-XTASK-003

Covers: R-XTASK-003
Kind: generated-test

```gherkin
Given the project, and a directory shop_api that holds a hand-written app.py, a hand-written extra.py, a notes.txt starting with FIRST_LINE, and old.py starting with FIRST_LINE
When main exports there without and then with --overwrite
Then the first returns 1, names app.py on stderr and changes nothing; the second returns 0, replaces app.py, prints that old.py was removed and removes it, and leaves extra.py and notes.txt as they were
```
