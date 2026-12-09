#!/usr/bin/env python3
"""build_wheel.py: build a self-contained dmt wheel.

HAND-AUTHORED REPO TOOL (hotdocs `tools/`): never run by a gate, writes
only under dist/ and pip's temporary build directory. Every standard
build already ships the generated components (setup.py copies gen/ to
dmt/gen/ in the wheel), so this is a shortcut for
`pip wheel --no-deps -w dist .`; `python -m build` works as well.

Usage: python tools/build_wheel.py [--out dist]
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def build(out: Path) -> Path:
    if not (REPO / "gen" / "dmt-cli" / "dmt_cli.py").is_file():
        raise SystemExit("gen/dmt-cli is missing: generate the components first")
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps", "-w", str(out), str(REPO)],
        check=True,
    )
    wheels = sorted(out.glob("dmt_modeling-*.whl"), key=lambda p: p.stat().st_mtime)
    return wheels[-1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(REPO / "dist"))
    args = parser.parse_args()
    print(build(Path(args.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
