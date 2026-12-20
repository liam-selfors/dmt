"""setup.py: ship gen/ and specs/ in every standard dmt build (issue #8).

HAND-AUTHORED BUILD CONFIG, not a spec-driven component. All metadata
lives in pyproject.toml; this file only adds a build_py step.

The components under gen/ are data found by path (decision D1), not
importable packages, so setuptools would leave them out of a wheel. This
step copies gen/ to `dmt/gen/` inside the build, next to the top-level
`dmt_entry` module, so `pip install .`, `pip install git+...` and
`python -m build` all produce a `dmt` command that runs. It copies
specs/ to `dmt/specs/` too, so a hotdocs project that builds on dmt
(hotdocs D415) finds dmt's interfaces through the `hotdocs.projects`
entry point in an installed package as well as in a checkout. An editable
install (`pip install -e .`) copies nothing: the entry module finds the
checkout's own gen/ (see tools/dmt_entry.py).

The build fails if gen/dmt-cli is missing, rather than installing a
command that cannot run.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py

HERE = Path(__file__).resolve().parent
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache")


class build_py_with_gen(build_py):
    def run(self) -> None:
        super().run()
        if getattr(self, "editable_mode", False):
            return
        if not (HERE / "gen" / "dmt-cli" / "dmt_cli.py").is_file():
            raise SystemExit(
                "dmt build: gen/dmt-cli/dmt_cli.py is missing, so the dmt "
                "command could not run. Build from a checkout (or an sdist "
                "made from one) whose components are generated."
            )
        if not (HERE / "specs" / "components").is_dir():
            raise SystemExit(
                "dmt build: specs/components is missing, so projects that "
                "build on dmt could not read its interfaces. Build from a "
                "checkout or an sdist made from one."
            )
        for name in ("gen", "specs"):
            dest = Path(self.build_lib) / "dmt" / name
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(HERE / name, dest, ignore=IGNORE)


setup(cmdclass={"build_py": build_py_with_gen})
