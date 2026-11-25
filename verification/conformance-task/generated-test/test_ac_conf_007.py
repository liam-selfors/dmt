# hotdocs-criterion: sha256:f5d67db2ae4ff7654e76bd3c7afd516ce3afe57fdb96c9b48def5bcc71987b80
import copy
import importlib.util
import os
import sys
from pathlib import Path

import conformance_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def set_field(value, name, new):
    if isinstance(value, dict):
        value = dict(value)
        value[name] = new
        return value
    value = copy.copy(value)
    setattr(value, name, new)
    return value


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dependency_path(slug):
    gen = next(p for p in Path(conformance_task.__file__).resolve().parents if p.name == "gen")
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def loaded_dependency(slug):
    module_name = slug.replace("-", "_")
    path = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def make_project(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "dmt_project.yml").write_text(
        "name: conf\n" + "config-version: 1\n" + "profile: conf\n"
    )
    db_path = str(tmp_path / "dev.duckdb")
    (proj / "profiles.yml").write_text(
        "conf:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n"
    )
    return proj


def test_ac_conf_007_failure_reporting(tmp_path, monkeypatch, capsys):
    proj = make_project(tmp_path)
    argv = [
        "conformance",
        "--project-dir", str(proj),
        "--profiles-dir", str(proj),
        "--target", "dev",
    ]

    # Given: one main run of the project.
    conformance_task.main(list(argv))
    capsys.readouterr()

    mp = loaded_dependency("migration-planner")
    it = loaded_dependency("integrity-tests")

    # First run: second plan (previous not None) has the first plan's first step.
    real_plan = mp.plan
    state = {}

    def fake_plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False, repo_root=None):
        p = real_plan(manifest, catalog, dialect, previous=previous, select=select,
                      strict=strict, repo_root=repo_root)
        if previous is None:
            state["first"] = p
            return p
        first_step = list(field(state["first"], "steps"))[0]
        state["step"] = first_step
        return set_field(p, "steps", [first_step])

    monkeypatch.setattr(mp, "plan", fake_plan)
    rc1 = conformance_task.main(list(argv))
    out1 = capsys.readouterr().out
    monkeypatch.undo()

    assert rc1 == 1, out1
    assert "step" in state, out1
    description = field(state["step"], "description")
    assert ("FAIL idempotent: second plan has 1 steps: " + description) in out1, out1
    assert "SKIP valid_rows" in out1, out1

    # Second run: plan restored, run_tests gets one extra failing result.
    assert mp.plan is real_plan
    real_run_tests = it.run_tests

    def fake_run_tests(tests, connection, dialect, *, sample_size=5):
        res = real_run_tests(tests, connection, dialect, sample_size=sample_size)
        extra_fields = dict(
            name="t1",
            unique_id="entity.dmt_conformance.cf_note",
            kind="primary_key",
            constraint="pk_cf_note",
            mode="test",
            sql="select 1",
            status="fail",
            failures=2,
            sample=[],
            message="bad rows",
        )
        if hasattr(it, "TestResult"):
            extra = it.TestResult(**extra_fields)
        else:
            extra = extra_fields
        results = list(field(res, "results")) + [extra]
        return set_field(res, "results", results)

    monkeypatch.setattr(it, "run_tests", fake_run_tests)
    rc2 = conformance_task.main(list(argv))
    out2 = capsys.readouterr().out
    monkeypatch.undo()

    assert rc2 == 1, out2
    assert "FAIL integrity_tests: t1: fail bad rows" in out2, out2
    assert "PASS orphan" in out2, out2
    assert "Conformance: 6/7 checks passed on duckdb (dev)" in out2, out2