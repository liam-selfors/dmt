# hotdocs-criterion: sha256:a92d234825f31771e0b87852978f1c4c2fe80eefc99cf4978bff05244fef100c
"""AC-CTASK-003: compile_context reports E301 for invalid physical options and
E302 for strict_constraints violations, with ok false and no manifest."""

import argparse
from pathlib import Path

import pytest

import compile_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROFILES = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)

PHYSICAL_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
    "    primary_key: [id]\n"
    "    physical:\n"
    "      duckdb:\n"
    "        cluster_by: [id]\n"
)

STRICT_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
    "    primary_key: [id]\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "      - name: amount\n"
    "        type: decimal(10,2)\n"
    "    primary_key: [id]\n"
    "    checks:\n"
    "      - expression: \"amount >= 0\"\n"
    "    foreign_keys:\n"
    "      - columns: [customer_id]\n"
    "        references: \"ref('customer')\"\n"
)


def make_project(root, project_yml, model_text):
    root.mkdir(parents=True, exist_ok=True)
    (root / "dmt_project.yml").write_text(project_yml)
    (root / "profiles.yml").write_text(PROFILES)
    models = root / "models"
    models.mkdir()
    (models / "orders.yml").write_text(model_text)
    return root


def run_compile(project_dir):
    parser = argparse.ArgumentParser()
    compile_task.add_common_arguments(parser)
    args = parser.parse_args(
        ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]
    )
    ctx = compile_task.build_context(args)
    return compile_task.compile_context(ctx)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)


def test_physical_option_error_is_e301(tmp_path):
    project = make_project(
        tmp_path / "physical",
        "name: shop\nconfig-version: 1\n",
        PHYSICAL_MODEL,
    )
    outcome = run_compile(project)

    assert field(outcome, "ok") is False
    assert field(outcome, "manifest") is None
    diags = list(field(outcome, "diagnostics"))
    matching = [
        d for d in diags
        if field(d, "code") == "E301" and "cluster_by" in str(field(d, "message"))
    ]
    assert matching, "expected an E301 diagnostic mentioning cluster_by, got: " + repr(
        [(field(d, "code"), field(d, "message")) for d in diags]
    )
    assert all(field(d, "severity") == "error" for d in matching)


def test_strict_constraints_error_is_e302(tmp_path):
    project = make_project(
        tmp_path / "strict",
        "name: shop\nconfig-version: 1\ndefaults:\n  strict_constraints: true\n",
        STRICT_MODEL,
    )
    outcome = run_compile(project)

    assert field(outcome, "ok") is False
    assert field(outcome, "manifest") is None
    diags = list(field(outcome, "diagnostics"))
    matching = [
        d for d in diags
        if field(d, "code") == "E302"
        and "strict_constraints" in str(field(d, "message"))
    ]
    assert matching, "expected an E302 diagnostic mentioning strict_constraints, got: " + repr(
        [(field(d, "code"), field(d, "message")) for d in diags]
    )
    assert all(field(d, "severity") == "error" for d in matching)