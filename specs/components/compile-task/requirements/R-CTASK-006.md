# R-CTASK-006

**R-CTASK-006** — `dmt compile` MUST call `compile_context`, print diagnostics, and when ok write `<target_dir>/manifest.json` with `manifest-types` `write_manifest` and print `Compiled <e> entities, <s> sources, <r> relationships`, returning 0; otherwise return 1 without writing a manifest.
