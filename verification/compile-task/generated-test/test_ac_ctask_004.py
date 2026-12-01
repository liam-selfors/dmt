# hotdocs-criterion: sha256:4f6d6edf4e369e9ec28a33b5e80f6fcd7b52c44373d018d312eed265261d5e63
"""AC-CTASK-004: print_diagnostics writes errors (in given order), then
warnings, then the "<e> error(s), <w> warning(s)" summary line."""

import dataclasses
import importlib.util
import io
import sys
from pathlib import Path

import compile_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


@dataclasses.dataclass(frozen=True)
class _StandInDiagnostic:
    severity: str
    code: str
    message: str
    path: object = None
    line: object = None
    node: object = None

    def __str__(self):
        return (
            str(self.path) + ":" + str(self.line) + ": "
            + self.severity + " " + self.code + ": " + self.message
        )


def _diagnostic_class():
    """Use model-compiler's real Diagnostic when it can be located and
    loaded; otherwise a stand-in with the same fields and str() shape."""
    try:
        gen = next(
            p for p in Path(compile_task.__file__).resolve().parents
            if p.name == "gen"
        )
    except StopIteration:
        return _StandInDiagnostic
    base = gen / "model-compiler"
    flat = base / "model_compiler.py"
    pkg = base / "model_compiler" / "__init__.py"
    path = flat if flat.is_file() else pkg
    if not path.is_file():
        return _StandInDiagnostic
    existing = sys.modules.get("model_compiler")
    try:
        if existing is not None and getattr(existing, "__file__", None) and \
                Path(existing.__file__).resolve() == path.resolve():
            module = existing
        else:
            module = load_module(str(path), "model_compiler")
        cls = getattr(module, "Diagnostic")
    except Exception:
        return _StandInDiagnostic
    return cls


def _make(cls, severity, code, message, path, line):
    return cls(
        severity=severity,
        code=code,
        message=message,
        path=path,
        line=line,
        node=None,
    )


def test_ac_ctask_004_errors_then_warnings_then_summary():
    cls = _diagnostic_class()
    w1 = _make(cls, "warning", "W1", "first warning", "a.yml", 3)
    e2 = _make(cls, "error", "E2", "second error", "b.yml", 1)
    e1 = _make(cls, "error", "E1", "first error", "a.yml", 2)
    diagnostics = [w1, e2, e1]

    buf = io.StringIO()
    result = compile_task.print_diagnostics(diagnostics, buf)
    assert result is None

    lines = buf.getvalue().splitlines()
    while lines and lines[-1] == "":
        lines.pop()

    expected = [str(e2), str(e1), str(w1), "2 error(s), 1 warning(s)"]
    assert lines == expected

    # Sanity-check the documented str() shape of each diagnostic line.
    assert lines[0] == "b.yml:1: error E2: second error"
    assert lines[1] == "a.yml:2: error E1: first error"
    assert lines[2] == "a.yml:3: warning W1: first warning"