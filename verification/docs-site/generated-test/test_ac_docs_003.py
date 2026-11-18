# hotdocs-criterion: sha256:e41ac6961bfd70340276b4c67e86adfc12c7833025e61b7f3dad6e9c6550c2cc
"""AC-DOCS-003: page_script() parses under `node --check` and wires the page.

Given page_script()
When it is inspected and checked with node --check
Then it parses, and contains DOMContentLoaded, dmt-data, createViewer,
createExplorer and setLayout
"""

import shutil
import subprocess

import pytest

import docs_site


REQUIRED_TOKENS = [
    "DOMContentLoaded",
    "dmt-data",
    "createViewer",
    "createExplorer",
    "setLayout",
]


def _script():
    text = docs_site.page_script()
    assert isinstance(text, str)
    assert text.strip() != ""
    return text


def test_page_script_contains_required_tokens():
    text = _script()
    missing = [token for token in REQUIRED_TOKENS if token not in text]
    assert missing == [], "page_script() is missing: " + repr(missing)


def test_page_script_is_deterministic():
    assert docs_site.page_script() == docs_site.page_script()


def test_page_script_parses_with_node_check(tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    text = _script()
    path = tmp_path / "page_script.js"
    path.write_text(text, encoding="utf-8")
    result = subprocess.run(
        [node, "--check", str(path)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, (
        "node --check failed:\nstdout:\n"
        + result.stdout
        + "\nstderr:\n"
        + result.stderr
    )