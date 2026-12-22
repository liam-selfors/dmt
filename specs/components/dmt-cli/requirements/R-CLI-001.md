# R-CLI-001

**R-CLI-001** — `main` MUST, for `argv[0]` a verb of `interface/data/Verbs.md`, load that component's module from `<tool_root>/gen/<slug>/` (flat `<module>.py` or package) and return `int(<module>.main(argv, repo_root=<tool_root>) or 0)`, passing `argv` unchanged (verb included). Every row of `Verbs.md` dispatches this way, `export` (to `export-task`) included.
