#!/usr/bin/env python3
"""dmt_entry.py: the console entry point behind the `dmt` command.

HAND-AUTHORED REPO TOOL, not a spec-driven component (hotdocs
SPEC_GUIDELINES.md section 1, `tools/`). It does one thing: find the
`dmt-cli` component under a `gen/` directory, load it by path, and hand
it argv together with the tool root every component falls back to when
loading its dependencies (glossary "Dependency loading", decision D1).

`tool_root()` is also the `hotdocs.projects` entry point (hotdocs D415):
a hotdocs project that declares dmt as an upstream calls it to find
dmt's `gen/` and `specs/`, so it returns a root only when both are
present.

Three layouts are supported:
- a checkout installed with `pip install -e .`: this file is
  `<repo>/tools/dmt_entry.py` and the components are `<repo>/gen/`;
- any standard build (`pip install .`, `pip install git+...`,
  `python -m build`, tools/build_wheel.py): this file is
  `<site-packages>/dmt_entry.py` and setup.py has copied the components
  and the specs to `<site-packages>/dmt/gen/` and `<site-packages>/dmt/specs/`;
- a wheel from the old tools/build_wheel.py: this file is
  `<site-packages>/dmt/dmt_entry.py` and the components are
  `<site-packages>/dmt/gen/`.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent


def _tool_root() -> Path | None:
    for candidate in (_HERE / "dmt", _HERE, _HERE.parent):
        if (candidate / "gen" / "dmt-cli" / "dmt_cli.py").is_file():
            return candidate
    return None


def tool_root() -> str:
    """Return dmt's tool root: the directory holding `gen/` and `specs/`.

    This is the `hotdocs.projects` entry point. It raises when the
    installation has no components or no specs, so a hotdocs project
    that builds on dmt gets a clear error instead of a half-found root.
    """
    root = _tool_root()
    if root is None:
        raise FileNotFoundError(
            f"dmt: no gen/dmt-cli found next to {_HERE}; this installation "
            "has no components"
        )
    if not (root / "specs" / "components").is_dir():
        raise FileNotFoundError(
            f"dmt: {root} has no specs/components/; reinstall dmt from a "
            "build that ships its specs"
        )
    return str(root)


def main(argv: list[str] | None = None) -> int:
    root = _tool_root()
    if root is None:
        print(
            "dmt: the dmt-cli component is missing from this installation "
            f"(looked for gen/dmt-cli and dmt/gen/dmt-cli next to {_HERE}). "
            "Install dmt from a checkout with `pip install .` or "
            "`pip install -e .`, or from git with "
            "`pip install git+https://github.com/liam-selfors/dmt`.",
            file=sys.stderr,
        )
        return 3
    path = root / "gen" / "dmt-cli" / "dmt_cli.py"
    spec = importlib.util.spec_from_file_location("dmt_cli", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["dmt_cli"] = module
    spec.loader.exec_module(module)
    args = sys.argv[1:] if argv is None else argv
    return int(module.main(args, tool_root=str(root)) or 0)


if __name__ == "__main__":
    sys.exit(main())
