#!/usr/bin/env python3
"""build_wheel.py: build a self-contained dmt wheel.

HAND-AUTHORED REPO TOOL (hotdocs `tools/`): never run by a gate, writes
only under dist/ and a temporary directory. It copies every generated
component under gen/ into a package `dmt` next to the entry module, so
an installed wheel finds its components without an editable checkout
(see tools/dmt_entry.py).

Usage: python tools/build_wheel.py [--out dist]
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache")


def build(out: Path) -> Path:
    if not (REPO / "gen" / "dmt-cli" / "dmt_cli.py").is_file():
        raise SystemExit("gen/dmt-cli is missing: generate the components first")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        pkg = root / "dmt"
        pkg.mkdir()
        (pkg / "__init__.py").write_text('"""dmt: the data model as code."""\n')
        shutil.copy2(REPO / "tools" / "dmt_entry.py", pkg / "dmt_entry.py")
        shutil.copytree(REPO / "gen", pkg / "gen", ignore=IGNORE)
        shutil.copy2(REPO / "requirements.txt", root / "requirements.txt")
        shutil.copy2(REPO / "README.md", root / "README.md")
        shutil.copy2(REPO / "LICENSE", root / "LICENSE")
        pyproject = (REPO / "pyproject.toml").read_text()
        pyproject = pyproject.replace('dmt = "dmt_entry:main"', 'dmt = "dmt.dmt_entry:main"')
        head, _, _ = pyproject.partition("[tool.setuptools]")
        head += (
            # gen/ directories whose names are identifiers are namespace packages;
            # the rest (hyphenated component dirs) ship as dmt's package data.
            "[tool.setuptools.packages.find]\nwhere = [\".\"]\ninclude = [\"dmt\", \"dmt.*\"]\nnamespaces = true\n\n"
            "[tool.setuptools.package-data]\n\"*\" = [\"*\"]\ndmt = [\"gen/**/*\"]\n"
        )
        (root / "pyproject.toml").write_text(head)
        out.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [sys.executable, "-m", "pip", "wheel", "--no-deps", "-w", str(out), str(root)],
            check=True,
        )
    wheels = sorted(out.glob("dmt_modeling-*.whl"))
    return wheels[-1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(REPO / "dist"))
    args = parser.parse_args()
    print(build(Path(args.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
