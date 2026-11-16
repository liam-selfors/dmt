# R-DOCT-004

**R-DOCT-004** — `dmt erd export` MUST compile, build the graph with `erd-graph` restricted to the selected nodes (all when no selection; edges kept only when both ends are selected), export with `erd-exporters` `export(graph, --format, column_mode=--column-mode or all)`, and write the text to `--out` (printing `Wrote <path>`) or to stdout.
