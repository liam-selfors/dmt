# Manifest Types — Non-Functional Constraints

- **Standard library only.**
- **Deterministic JSON.** `write_manifest` output is byte-identical for
  equal manifests: keys in the order of the data documents, nodes sorted
  by unique id, 2-space indent, UTF-8, trailing newline.
- **Scale.** Writing then reading a manifest of 5000 nodes with 30
  columns each completes in under 5 seconds.
