"""ci_pytest_plugin.py: run dmt's acceptance tests with plain pytest (CI).

HAND-AUTHORED REPO TOOL (hotdocs `tools/`), never run by a gate. hotdocs
runs verification/ itself; this plugin lets plain pytest do the same
outside hotdocs, for GitHub Actions (.github/workflows/ci.yml):

- puts every component directory under gen/ on sys.path, the way the
  hotdocs runner does, so `import <component>` works in the tests;
- provides `browser` and `asset_runner` fixtures that skip the test.
  The real fixtures come from the hotdocs browser and asset drivers,
  which are not installed in CI. Those tests still run under
  `hotdocs verify` on a full development checkout.

Usage: PYTHONPATH=tools python -m pytest -p ci_pytest_plugin \
           --import-mode=importlib verification
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def pytest_configure(config: pytest.Config) -> None:
    for component in sorted((REPO / "gen").iterdir()):
        if component.is_dir() and str(component) not in sys.path:
            sys.path.append(str(component))


@pytest.fixture
def browser():
    pytest.skip("needs the hotdocs browser driver; runs under `hotdocs verify`")


@pytest.fixture
def asset_runner():
    pytest.skip("needs the hotdocs asset driver; runs under `hotdocs verify`")
