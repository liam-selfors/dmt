# hotdocs-criterion: sha256:5834b14f8de77a2b8677db5a096957835152dcb450a2687817b4a8ee34182615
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
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), "migration_planner")


def _replace(step, **changes):
    if isinstance(step, dict):
        new = dict(step)
        new.update(changes)
        return new
    return dataclasses.replace(step, **changes)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_ac_dtask_026_partial_validation_failure(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project = tmp_path / "shop"
    project.mkdir()
    db_path = str(project / "dev.duckdb")
    _write(project / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(
        project / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    _write(
        project / "models" / "customer.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n",
    )

    planner = _loaded_planner()
    original_plan = planner.plan

    extra = [
        (3, "SELECT 1", "validate check ck_a on main.customer"),
        (4, "SELECT * FROM no_such_table", "validate check ck_b on main.customer"),
        (5, "SELECT 2", "validate check ck_c on main.customer"),
    ]

    def replaced_plan(*args, **kwargs):
        p = original_plan(*args, **kwargs)
        steps = field(p, "steps")
        if steps:
            last = steps[-1]
            for index, sql, description in extra:
                steps.append(
                    _replace(
                        last,
                        index=index,
                        phase="validate",
                        kind="validate_constraint",
                        classification="safe",
                        sql=sql,
                        description=description,
                    )
                )
        return p

    monkeypatch.setattr(planner, "plan", replaced_plan)

    rc = deploy_task.main(["apply", "--project-dir", str(project)])
    out = capsys.readouterr().out
    lines = [line.rstrip() for line in out.splitlines()]

    assert rc == 1, out
    assert "[3] success validate check ck_a on main.customer" in lines, out
    assert "[4] error validate check ck_b on main.customer" in lines, out
    assert "[5] success validate check ck_c on main.customer" in lines, out
    assert (
        "Apply partly complete: 1 of 3 constraint validation(s) failed; "
        "those constraints are in place but existing rows were not checked"
    ) in lines, out
    for forbidden in ("Apply failed", "Apply complete", "Converged", "did not converge"):
        assert forbidden not in out, out

    rr_path = project / "target" / "run_results.json"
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