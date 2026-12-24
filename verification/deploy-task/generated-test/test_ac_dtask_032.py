# hotdocs-criterion: sha256:3a4955c351040944d06c8640c827279f55078d383baebc9d61c790ad0134d692
"""AC-DTASK-032 (R-DTASK-017): a raw default that the database rewrites makes
`apply` report non-convergence with a "write in the model:" hint whose text,
pasted into the model, plans with no change."""

import json
import os
import re
import uuid
from pathlib import Path

import pytest

import deploy_task


DSN_ENV = "DMT_TEST_POSTGRES_DSN"

EXPECTED_LINE = '    write in the model: default: {sql: "lower(\'X\'::text)"}'
HINT_PREFIX = "write in the model: "


def _write_project(project_dir, dsn, schema, c_default_text):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: " + json.dumps(dsn) + "\n"
        + "      schema: " + schema + "\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    _write_model(project_dir, c_default_text)


def _write_model(project_dir, c_default_text):
    models = project_dir / "models"
    models.mkdir(parents=True, exist_ok=True)
    u_default_text = "default: {sql: " + json.dumps("gen_random_uuid()") + "}"
    model = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: t\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: c\n"
        + "        type: string\n"
        + "        " + c_default_text + "\n"
        + "      - name: u\n"
        + "        type: uuid\n"
        + "        " + u_default_text + "\n"
    )
    (models / "t.yml").write_text(model, encoding="utf-8")


def _drop_schema(dsn, schema):
    try:
        import psycopg  # installed whenever the postgres connector can run
    except Exception:
        return
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


def test_ac_dtask_032_write_in_the_model_hint_converges(tmp_path, capsys, monkeypatch):
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    schema = "dmt_ac032_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "shop"
    first_default = "default: {sql: " + json.dumps("lower('X')") + "}"
    _write_project(project_dir, dsn, schema, first_default)

    common = ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]

    try:
        capsys.readouterr()
        rc = deploy_task.main(["apply"] + common)
        out = capsys.readouterr().out

        assert rc == 1, out
        assert "Apply did not converge" in out, out

        lines = out.splitlines()
        matching = [line for line in lines if line == EXPECTED_LINE]
        assert len(matching) == 1, out
        hint_lines = [line for line in lines if HINT_PREFIX in line]
        assert len(hint_lines) == 1, out

        # Nothing about u: its raw default converged, so it is not reported.
        assert "gen_random_uuid" not in out, out
        tail = out[out.index("Apply did not converge"):]
        for line in tail.splitlines():
            assert not re.search(r"\bu\b", line), out

        # Paste the hint's text into the model file.
        pasted = matching[0].split(HINT_PREFIX, 1)[1]
        assert pasted == 'default: {sql: "lower(\'X\'::text)"}'
        _write_model(project_dir, pasted)

        capsys.readouterr()
        rc2 = deploy_task.main(["plan", "--detailed-exitcode"] + common)
        out2 = capsys.readouterr().out

        assert rc2 == 0, out2
        assert "No changes." in out2, out2
    finally:
        _drop_schema(dsn, schema)