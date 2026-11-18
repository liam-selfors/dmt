# hotdocs-criterion: sha256:e2521c8284b3594dc3b76663df47d138cd15324adde91d4cfe3b3d0a1383b301
import json
import shutil
import subprocess

import pytest

import erd_viewer_interact


RUNNER_JS = (
    "const fs = require('fs');\n"
    "const vm = require('vm');\n"
    "const code = fs.readFileSync(process.argv[2], 'utf8');\n"
    "vm.runInThisContext(code);\n"
    "const q = globalThis.DMT.query;\n"
    "const first = q.parseHash('#focus=entity.shop.orders&hops=2&q=a%20b&path=x,y');\n"
    "const second = q.formatHash({q: 'a b', focus: 'f'});\n"
    "process.stdout.write(JSON.stringify({first: first, second: second}));\n"
)


def test_ac_vint_004_parse_and_format_hash(tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")

    source = erd_viewer_interact.script()
    assert isinstance(source, str)

    script_path = tmp_path / "interact.js"
    script_path.write_text(source, encoding="utf-8")
    runner_path = tmp_path / "runner.js"
    runner_path.write_text(RUNNER_JS, encoding="utf-8")

    proc = subprocess.run(
        [node, str(runner_path), str(script_path)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, "node failed: " + proc.stderr

    result = json.loads(proc.stdout)

    first = result["first"]
    assert first == {
        "focus": "entity.shop.orders",
        "hops": 2,
        "q": "a b",
        "path": ["x", "y"],
    }
    assert isinstance(first["hops"], int) and not isinstance(first["hops"], bool)

    assert result["second"] == "#focus=f&q=a%20b"