# R-REV-007

**R-REV-007** — `write_model_files` MUST create directories as needed and write each file; when any target file exists and `overwrite` is false it MUST raise `ReverseEngineerError` listing the existing files before writing anything.
