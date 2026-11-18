# R-ERDX-004

**R-ERDX-004** — `export` MUST use a given `layout` and never load `erd-layout` then, and MUST NOT load `erd-layout` for any format other than `svg`. When it does load `erd-layout`, it MUST follow the glossary's Dependency loading from `repo_root`, and the search for a `gen` ancestor MUST stop at the filesystem root: if neither `<repo_root>/gen/erd-layout/` nor a tool-root copy exists, `export` MUST raise `ImportError` whose message names `erd-layout`, never loop.
