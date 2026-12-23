# hotdocs-criterion: sha256:5a5ead0679430a3ca1b9fa109a2709a5761fc44a9c051d63dafb52348baccf53
"""AC-DTASK-026: a partial apply (one of three validations fails) reports
per-change lines, the partly-complete summary, returns 1 and writes
run_results.json with status partial."""

import dataclasses
import importlib.util
import json
import os
import sys
from pathlib import Path

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _planner_path():
    gen = next(p for p in Path(deploy_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "migration-planner"
    flat = base / "migration_planner.py"
    if flat.is_file():
        return flat
    return base / "migration_planner" / "__init__.py"


def _loaded_planner():
    path = _planner_path().resolve()
    existing = sys.modules.get("migration_planner")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path:
            return existing
    return load_module(str(path), "migration_planner")


def _replace_step(step, **changes):
    if isinstance(step, dict):
        new = dict(step)
        new.update(changes)
        return new
    return dataclasses.replace(step, **changes)


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "customer.yml").write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
    )
    return db_path


def test_ac_dtask_026_partial_apply_reports_failed_validation(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = tmp_path / "shop"
    db_path = _write_project(project_dir)

    planner = _loaded_planner()
    original = planner.plan

    extra = [
        (3, "SELECT 1", "validate check ck_a on main.customer"),
        (4, "SELECT * FROM no_such_table", "validate check ck_b on main.customer"),
        (5, "SELECT 2", "validate check ck_c on main.customer"),
    ]

    def wrapped_plan(*args, **kwargs):
        p = original(*args, **kwargs)
        steps = list(field(p, "steps"))
        if steps:
            last = steps[-1]
            for index, sql, description in extra:
                steps.append(
                    _replace_step(
                        last,
                        index=index,
                        phase="validate",
                        kind="validate_constraint",
                        classification="safe",
                        sql=sql,
                        description=description,
                    )
                )
            if isinstance(p, dict):
                p["steps"] = steps
            else:
                p.steps = steps
        return p

    monkeypatch.setattr(planner, "plan", wrapped_plan)

    code = deploy_task.main(["apply", "--project-dir", str(project_dir)])
    out = capsys.readouterr().out

    assert code == 1, out
    lines = [line.strip() for line in out.splitlines()]
    for expected in (
        "[3] success validate check ck_a on main.customer",
        "[4] error validate check ck_b on main.customer",
        "[5] success validate check ck_c on main.customer",
        "Apply partly complete: 1 of 3 constraint validation(s) failed; "
        "those constraints are in place but existing rows were not checked",
    ):
        assert expected in lines, out
    for forbidden in ("Apply failed", "Apply complete", "Converged", "did not converge"):
        assert forbidden not in out, out

    rr_path = project_dir / "target" / "run_results.json"
    assert rr_path.is_file()
    rr = json.loads(rr_path.read_text())
    assert rr["status"] == "partial"
    assert len(rr["results"]) == 5

    import duckdb

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT COUNT(*) FROM information_schema.tables "
            "WHERE lower(table_schema) = 'main' AND lower(table_name) = 'customer'"
        ).fetchall()
    finally:
        con.close()
    assert rows[0][0] == 1