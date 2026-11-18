# hotdocs-criterion: sha256:f96f6d41eac50f59c02f74bac2f23dfaaba75dcc9495a428597d25dd429137eb
import re
import shutil
import subprocess

import pytest

import erd_viewer_render


METHOD_NAMES = [
    "fit",
    "zoom",
    "panBy",
    "center",
    "highlight",
    "setVisible",
    "setLayout",
    "getTransform",
    "exportSvg",
    "on",
]


def _source():
    src = erd_viewer_render.script()
    assert isinstance(src, str)
    assert src.strip() != ""
    return src


def test_script_contains_request_animation_frame():
    src = _source()
    assert "requestAnimationFrame" in src


@pytest.mark.parametrize("name", METHOD_NAMES)
def test_script_contains_viewer_method_name(name):
    src = _source()
    pattern = r"(?<![A-Za-z0-9_$])" + re.escape(name) + r"(?![A-Za-z0-9_$])"
    assert re.search(pattern, src) is not None, "method name missing: " + repr(name)


def test_script_passes_node_check(tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    src = _source()
    js_path = tmp_path / "dmt_viewer.js"
    js_path.write_text(src, encoding="utf-8")
    result = subprocess.run(
        [node, "--check", str(js_path)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, (
        "node --check failed:\nstdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )