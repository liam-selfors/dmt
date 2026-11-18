# hotdocs-criterion: sha256:b86517d54a63aeb272d9185a4152831cedd0d6d05dcb69f9542578c955824066
import json
import re
import shutil
import subprocess

import pytest

import erd_viewer_render


def _run_node(tmp_path, calls_js):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not available")
    script_path = tmp_path / "viewer.js"
    script_path.write_text(erd_viewer_render.script(), encoding="utf-8")
    runner_path = tmp_path / "runner.js"
    runner_src = (
        "const fs = require('fs');\n"
        "const vm = require('vm');\n"
        "const src = fs.readFileSync(process.argv[2], 'utf8');\n"
        "vm.runInThisContext(src);\n"
        "const R = globalThis.DMT.render;\n"
        "const out = " + calls_js + ";\n"
        "process.stdout.write(JSON.stringify(out));\n"
    )
    runner_path.write_text(runner_src, encoding="utf-8")
    proc = subprocess.run(
        [node, str(runner_path), str(script_path)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, "node failed: " + proc.stderr
    return json.loads(proc.stdout)


_TOKEN = re.compile(
    r"[MmLlHhVvZzAaCcQqSsTt]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
)

_PARAM_COUNTS = {
    "M": 2, "L": 2, "H": 1, "V": 1, "Z": 0, "A": 7,
    "C": 6, "Q": 4, "S": 4, "T": 2,
}


def _line_segments(d):
    """Parse an SVG path d string into straight line segments ((x0,y0),(x1,y1))."""
    tokens = _TOKEN.findall(d)
    segments = []
    cx = cy = 0.0
    sx = sy = 0.0
    cmd = None
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.isalpha():
            cmd = tok
            i += 1
            if cmd in "Zz":
                if (cx, cy) != (sx, sy):
                    segments.append(((cx, cy), (sx, sy)))
                cx, cy = sx, sy
                continue
        if cmd is None:
            raise AssertionError("path does not start with a command: " + repr(d))
        n = _PARAM_COUNTS[cmd.upper()]
        params = [float(t) for t in tokens[i:i + n]]
        assert len(params) == n, "malformed path: " + repr(d)
        i += n
        rel = cmd.islower()
        up = cmd.upper()
        if up == "M":
            x, y = params
            if rel:
                x, y = cx + x, cy + y
            cx, cy = x, y
            sx, sy = x, y
            # subsequent implicit pairs are lineto
            cmd = "l" if rel else "L"
        elif up == "L":
            x, y = params
            if rel:
                x, y = cx + x, cy + y
            segments.append(((cx, cy), (x, y)))
            cx, cy = x, y
        elif up == "H":
            x = params[0] + (cx if rel else 0)
            segments.append(((cx, cy), (x, cy)))
            cx = x
        elif up == "V":
            y = params[0] + (cy if rel else 0)
            segments.append(((cx, cy), (cx, y)))
            cy = y
        else:
            x, y = params[-2], params[-1]
            if rel:
                x, y = cx + x, cy + y
            cx, cy = x, y
    return segments


def test_ac_vren_002_crow_foot_paths(tmp_path):
    out = _run_node(
        tmp_path,
        "[R.crowFoot(100, 50, 'right', 'many', false), "
        "R.crowFoot(100, 50, 'left', 'one', true)]",
    )
    many, one_opt = out

    assert isinstance(many, str) and many != ""
    assert isinstance(one_opt, str) and one_opt != ""
    assert many.lstrip().startswith("M")
    assert one_opt.lstrip().startswith("M")

    segments = _line_segments(many)
    reaching = [
        s for s in segments
        if abs(s[0][0] - 112) < 1e-6 or abs(s[1][0] - 112) < 1e-6
    ]
    assert len(reaching) >= 3, (
        "expected three line segments reaching x = 112 in " + repr(many)
    )
    max_x = max(max(a[0], b[0]) for a, b in segments)
    assert abs(max_x - 112) < 1e-6, "fan should reach exactly x = 112: " + repr(many)

    assert "A" in one_opt, "optional marker should contain an A arc: " + repr(one_opt)