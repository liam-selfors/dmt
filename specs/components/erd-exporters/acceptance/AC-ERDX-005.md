# AC-ERDX-005

Covers: R-ERDX-004
Kind: generated-test

Fixture: `repo` is a temporary directory holding `gen/erd-layout/erd_layout.py`, a fake whose `layout(graph, *, column_mode="keys", direction="LR")` appends `column_mode` to a log file `repo/calls.txt` and returns AC-ERDX-004's layout. `empty` is a temporary directory with no `gen/`. The graph is AC-ERDX-004's.

```gherkin
Given the fake erd-layout under repo
When export(graph, "svg", column_mode="keys", repo_root=repo) is called
Then calls.txt contains exactly "keys" once and the svg width is "280"

When export(graph, "svg", layout=<AC-ERDX-004 layout>, repo_root=repo) and export(graph, "mermaid", repo_root=empty) are called
Then calls.txt is unchanged and both return strings

Given erd_exporters.py copied alone into a fresh temporary directory with no "gen" ancestor and loaded from there with importlib
When its export(graph, "svg", repo_root=empty) is called
Then ImportError is raised within 10 seconds and its message contains "erd-layout"
```
