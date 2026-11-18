# hotdocs-criterion: sha256:23dbbd472e6ee044681ba4b18d9b39a5e48451ca28bcb37480bc26b76802f19f
import json
import shutil
import subprocess

import pytest

import erd_viewer_render


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


RUNNER = (
    "const fs = require('fs');\n"
    "const vm = require('vm');\n"
    "globalThis.DMT = {keep: 1};\n"
    "const src = fs.readFileSync(process.argv[2], 'utf8');\n"
    "vm.runInThisContext(src);\n"
    "const R = globalThis.DMT.render;\n"
    "const out = {\n"
    "  keep: globalThis.DMT.keep,\n"
    "  hasCreateViewer: typeof globalThis.DMT.createViewer,\n"
    "  first: R.fitTransform({w: 1000, h: 500}, {w: 600, h: 400}),\n"
    "  second: R.fitTransform({w: 10, h: 10}, {w: 600, h: 400}),\n"
    "  sales: R.areaColor('sales'),\n"
    "  none: R.areaColor(null),\n"
    "  chg: R.changeClass('added')\n"
    "};\n"
    "process.stdout.write(JSON.stringify(out));\n"
)


def expected_area_color(name):
    h = (sum(ord(c) for c in name) * 37) % 360
    return "hsl(" + str(h) + ", 55%, 92%)"


def test_ac_vren_001(tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")

    js = erd_viewer_render.script()
    assert isinstance(js, str) and js.strip()

    script_path = tmp_path / "viewer.js"
    script_path.write_text(js, encoding="utf-8")
    runner_path = tmp_path / "runner.js"
    runner_path.write_text(RUNNER, encoding="utf-8")

    proc = subprocess.run(
        [node, str(runner_path), str(script_path)],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=str(tmp_path),
    )
    assert proc.returncode == 0, "node failed: " + proc.stderr
    out = json.loads(proc.stdout)

    # Existing DMT members are preserved.
    assert out["keep"] == 1
    assert out["hasCreateViewer"] == "function"

    first = out["first"]
    assert field(first, "scale") == pytest.approx(0.52)
    assert field(first, "tx") == pytest.approx(40)
    assert field(first, "ty") == pytest.approx(70)

    second = out["second"]
    assert field(second, "scale") == pytest.approx(2)

    assert out["sales"] == expected_area_color("sales")
    assert out["sales"] == "hsl(32, 55%, 92%)"
    assert out["none"] == "#ffffff"

    assert out["chg"] == "chg-added"