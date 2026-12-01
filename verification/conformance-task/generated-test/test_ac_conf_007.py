# hotdocs-criterion: sha256:3ac20ca613d61d26468d77ce277752625c2644eb7de9e0cc5d7bba33494c8675
import importlib.util
import sys
from pathlib import Path

import pytest

import conformance_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def set_field(value, name, new):
    if isinstance(value, dict):
        value[name] = new
    else:
        setattr(value, name, new)


def gen_dir():
    return next(p for p in Path(conformance_task.__file__).resolve().parents if p.name == "gen")


def dep_module(slug):
    name = slug.replace("-", "_")
    base = gen_dir() / slug
    flat = base / (name + ".py")
    path = flat if flat.is_file() else base / name / "__init__.py"
    existing = sys.modules.get(name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), name)


def make_project(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "dmt_project.yml").write_text(
        "name: cf\nconfig-version: 1\nprofile: cf\n"
    )
    db_path = str(tmp_path / "cf.duckdb")
    (proj / "profiles.yml").write_text(
        "cf:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    return proj


def test_ac_conf_007(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    proj = make_project(tmp_path)
    repo_root = str(gen_dir().parent)
    argv = ["conformance", "--project-dir", str(proj), "--profiles-dir", str(proj)]

    # Given: the project after one main run
    rc0 = conformance_task.main(list(argv), repo_root=repo_root)
    capsys.readouterr()
    assert rc0 == 0

    migration_planner = dep_module("migration-planner")
    integrity_tests = dep_module("integrity-tests")

    # First run: second plan returns the first plan's first step
    real_plan = migration_planner.plan
    first_plans = []

    def fake_plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False, repo_root=None):
        p = real_plan(manifest, catalog, dialect, previous=previous, select=select,
                      strict=strict, repo_root=repo_root)
        if previous is None:
            first_plans.append(p)
            return p
        step = field(first_plans[0], "steps")[0]
        set_field(p, "steps", [step])
        return p

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(migration_planner, "plan", fake_plan)
        rc1 = conformance_task.main(list(argv), repo_root=repo_root)
        out1 = capsys.readouterr().out

    assert first_plans, "the first plan was not produced"
    first_step = field(first_plans[0], "steps")[0]
    lines1 = [line.rstrip() for line in out1.splitlines()]
    assert rc1 == 1
    expected = "FAIL idempotent: second plan has 1 steps: " + field(first_step, "description")
    assert expected in lines1, out1
    assert "SKIP valid_rows" in lines1, out1

    # Second run: plan restored, run_tests adds a failing result
    real_run_tests = integrity_tests.run_tests

    def fake_run_tests(tests, connection, dialect, *, sample_size=5):
        run = real_run_tests(tests, connection, dialect, sample_size=sample_size)
        extra = integrity_tests.TestResult(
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
        field(run, "results").append(extra)
        return run

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(integrity_tests, "run_tests", fake_run_tests)
        rc2 = conformance_task.main(list(argv), repo_root=repo_root)
        out2 = capsys.readouterr().out

    lines2 = [line.rstrip() for line in out2.splitlines()]
    assert rc2 == 1
    assert "FAIL integrity_tests: t1: fail bad rows" in lines2, out2
    assert "PASS orphan" in lines2, out2
    assert "Conformance: 6/7 checks passed on duckdb (dev)" in lines2, out2