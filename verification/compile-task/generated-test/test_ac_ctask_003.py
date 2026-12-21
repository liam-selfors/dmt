# hotdocs-criterion: sha256:488bfca3d9982d20fe0836eb7b073e9501de0a5e76c8d78b63a458f9448fc89d
import argparse
import os

import compile_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(root, project_yml, model_yml):
    root = str(root)
    _write(os.path.join(root, "dmt_project.yml"), project_yml)
    _write(os.path.join(root, "profiles.yml"), PROFILES_YML)
    _write(os.path.join(root, "models", "shop.yml"), model_yml)
    return root


def _compile(project_dir):
    parser = argparse.ArgumentParser()
    compile_task.add_common_arguments(parser)
    args = parser.parse_args(
        ["--project-dir", project_dir, "--profiles-dir", project_dir, "--target", "dev"]
    )
    ctx = compile_task.build_context(args)
    return compile_task.compile_context(ctx)


def _clean_env(monkeypatch):
    for name in ("DMT_TARGET", "DMT_PROFILES_DIR"):
        monkeypatch.delenv(name, raising=False)


def test_ac_ctask_003_physical_option_error_e301(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    project_yml = "name: shop\nconfig-version: 1\n"
    model_yml = (
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "    primary_key:\n"
        "      - id\n"
        "    physical:\n"
        "      duckdb:\n"
        "        cluster_by:\n"
        "          - id\n"
    )
    project_dir = _make_project(tmp_path / "p1", project_yml, model_yml)
    outcome = _compile(project_dir)

    assert field(outcome, "ok") is False
    assert field(outcome, "manifest") is None
    diags = field(outcome, "diagnostics")
    matching = [
        d for d in diags
        if field(d, "code") == "E301" and "cluster_by" in field(d, "message")
    ]
    assert matching, [str(d) for d in diags]
    assert any(field(d, "severity") == "error" for d in matching)


def test_ac_ctask_003_strict_constraints_error_e302(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    project_yml = (
        "name: shop\n"
        "config-version: 1\n"
        "defaults:\n"
        "  strict_constraints: true\n"
    )
    model_yml = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "    primary_key:\n"
        "      - id\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "      - name: customer_id\n"
        "        type: integer\n"
        "      - name: amount\n"
        "        type: integer\n"
        "    primary_key:\n"
        "      - id\n"
        "    checks:\n"
        "      - expression: amount >= 0\n"
        "    foreign_keys:\n"
        "      - columns:\n"
        "          - customer_id\n"
        "        references: ref('customer')\n"
    )
    project_dir = _make_project(tmp_path / "p2", project_yml, model_yml)
    outcome = _compile(project_dir)

    assert field(outcome, "ok") is False
    assert field(outcome, "manifest") is None
    diags = field(outcome, "diagnostics")
    matching = [
        d for d in diags
        if field(d, "code") == "E302" and "strict_constraints" in field(d, "message")
    ]
    assert matching, [str(d) for d in diags]
    assert any(field(d, "severity") == "error" for d in matching)