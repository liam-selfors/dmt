# R-ITASK-003

**R-ITASK-003** — `dmt import ddl` MUST read each FILE as UTF-8, run `ddl-importer` `import_ddl(text, --dialect, default_schema=<flag, default public>)`, merge the catalogs (a later table with the same relation key replaces an earlier one, with a warning), print each warning as `warning: <text>`, convert and write as `import warehouse` does (fold case lower for snowflake and oracle), and return 0.
