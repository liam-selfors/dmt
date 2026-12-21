# hotdocs-criterion: sha256:32ae0da50f779cb64f1fb666453fab2dfac84d174c30be8dc7b8182d7ef43cf2
import importlib.util
import os
import sys
from pathlib import Path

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


def _tool_gen():
    return next(
        p for p in Path(conformance_task.__file__).resolve().parents if p.name == "gen"
    )


def _dep_path(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def loaded_dependency(gen, slug):
    """The dependency module as the dependency loading of the glossary shares it."""
    module_name = slug.replace("-", "_")
    path = _dep_path(gen, slug).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def make_project(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: conf_proj\n" + "config-version: 1\n" + "profile: conf_proj\n"
    )
    db_path = str(tmp_path / "conf.duckdb")
    (project / "profiles.yml").write_text(
        "conf_proj:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: "
        + repr(db_path)
        + "\n"
        + "      schema: main\n"
    )
    return project


def test_ac_conf_007(tmp_path, capsys):
    gen = _tool_gen()
    repo_root = str(gen.parent)
    project = make_project(tmp_path)
    argv = [
        "conformance",
        "--project-dir",
        str(project),
        "--profiles-dir",
        str(project),
    ]

    # Given the project of AC-CONF-006 after one main run
    conformance_task.main(list(argv), repo_root=repo_root)
    capsys.readouterr()

    migration_planner = loaded_dependency(gen, "migration-planner")
    integrity_tests = loaded_dependency(gen, "integrity-tests")

    # Run 1: second plan (previous not None) gets the first plan's first step.
    real_plan = migration_planner.plan
    captured = {}

    def fake_plan(manifest, catalog, dialect, *, previous=None, **kwargs):
        result = real_plan(manifest, catalog, dialect, previous=previous, **kwargs)
        if previous is None:
            steps = field(result, "steps")
            if steps and "first_step" not in captured:
                captured["first_step"] = steps[0]
        else:
            set_field(result, "steps", [captured["first_step"]])
        return result

    migration_planner.plan = fake_plan
    try:
        rc1 = conformance_task.main(list(argv), repo_root=repo_root)
    finally:
        migration_planner.plan = real_plan
    out1 = capsys.readouterr().out

    assert "first_step" in captured
    description = field(captured["first_step"], "description")
    assert rc1 == 1
    assert "FAIL idempotent: second plan has 1 steps: " + description in out1
    assert "SKIP valid_rows" in out1

    # Run 2: integrity tests report one extra failing result.
    real_run_tests = integrity_tests.run_tests

    def fake_run_tests(tests, connection, dialect, *, sample_size=5):
        result = real_run_tests(tests, connection, dialect, sample_size=sample_size)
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
        field(result, "results").append(extra)
        return result

    integrity_tests.run_tests = fake_run_tests
    try:
        rc2 = conformance_task.main(list(argv), repo_root=repo_root)
    finally:
        integrity_tests.run_tests = real_run_tests
    out2 = capsys.readouterr().out

    assert rc2 == 1
    assert "FAIL integrity_tests: t1: fail bad rows" in out2
    assert "PASS orphan" in out2
    assert "Conformance: 6/7 checks passed on duckdb (dev)" in out2