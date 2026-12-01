# hotdocs-criterion: sha256:b6e780df62cf17bd202b75986586bf5ece0668c47ce35c68963f72bf18589eb2
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import conformance_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(conformance_task.__file__).resolve().parents if p.name == "gen")


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _replace(value, name, new):
    if isinstance(value, dict):
        copy = dict(value)
        copy[name] = new
        return copy
    return dataclasses.replace(value, **{name: new})


def _write_project(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "dmt_project.yml").write_text(
        "name: cfproj\n" + "config-version: 1\n" + "profile: cfproj\n"
    )
    db_path = str(tmp_path / "dev.duckdb")
    (proj / "profiles.yml").write_text(
        "cfproj:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n"
    )
    return proj


def _lines(text):
    return [line.strip() for line in text.splitlines()]


def test_ac_conf_007(tmp_path, capsys):
    pytest.importorskip("duckdb")
    proj = _write_project(tmp_path)
    argv = ["conformance", "--project-dir", str(proj), "--profiles-dir", str(proj)]

    rc0 = conformance_task.main(list(argv))
    out0 = capsys.readouterr().out
    assert rc0 == 0, out0

    migration_planner = _dependency("migration-planner")
    integrity_tests = _dependency("integrity-tests")

    # Run 1: the second plan (previous not None) returns the first plan's first step.
    real_plan = migration_planner.plan
    first_steps = []

    def fake_plan(manifest, catalog, dialect, *, previous=None, select=None,
                  strict=False, repo_root=None):
        result = real_plan(manifest, catalog, dialect, previous=previous,
                           select=select, strict=strict, repo_root=repo_root)
        if previous is None:
            steps = list(field(result, "steps"))
            if steps and not first_steps:
                first_steps.append(steps[0])
            return result
        assert first_steps, "no first plan step was recorded"
        return _replace(result, "steps", [first_steps[0]])

    migration_planner.plan = fake_plan
    try:
        rc1 = conformance_task.main(list(argv))
    finally:
        migration_planner.plan = real_plan
    out1 = capsys.readouterr().out

    assert first_steps, out1
    description = field(first_steps[0], "description")
    lines1 = _lines(out1)
    assert rc1 == 1, out1
    assert "FAIL idempotent: second plan has 1 steps: " + description in lines1, out1
    assert "SKIP valid_rows" in lines1, out1

    # Run 2: run_tests reports one extra failing test t1.
    real_run_tests = integrity_tests.run_tests
    TestResult = getattr(integrity_tests, "TestResult")

    def fake_run_tests(tests, connection, dialect, *, sample_size=5):
        run = real_run_tests(tests, connection, dialect, sample_size=sample_size)
        extra = TestResult(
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
        return _replace(run, "results", list(field(run, "results")) + [extra])

    integrity_tests.run_tests = fake_run_tests
    try:
        rc2 = conformance_task.main(list(argv))
    finally:
        integrity_tests.run_tests = real_run_tests
    out2 = capsys.readouterr().out

    lines2 = _lines(out2)
    assert rc2 == 1, out2
    assert "FAIL integrity_tests: t1: fail bad rows" in lines2, out2
    assert "PASS orphan" in lines2, out2
    assert "Conformance: 6/7 checks passed on duckdb (dev)" in lines2, out2