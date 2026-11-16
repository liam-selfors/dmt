import os

import pytest

import project_config


BASE_YML = """name: shop
config-version: 1
models:
  shop:
    "+tags": [a]
    "+schema": core
    finance:
      "+tags": [b, a]
      "+schema": fin
      "+meta": {x: 1}
      ledger:
        "+meta": {y: 2}
"""

COLOUR_YML = """name: shop
config-version: 1
models:
  shop:
    "+tags": [a]
    "+colour": red
"""


def _write_project(tmp_path, sub, text):
    d = tmp_path / sub
    d.mkdir()
    (d / "dmt_project.yml").write_text(text, encoding="utf-8")
    (d / "models").mkdir()
    return str(d)


def _as_dict(value):
    if isinstance(value, dict):
        return {k: _as_dict(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_as_dict(v) for v in value]
    return value


def test_folder_config_merges_and_rejects_unknown_key(tmp_path, monkeypatch):
    monkeypatch.delenv("VAR-DMT-PROFILES-DIR", raising=False)
    monkeypatch.delenv("VAR-DMT-TARGET", raising=False)

    project_dir = _write_project(tmp_path, "shop", BASE_YML)
    project = project_config.load_project(project_dir)

    top = _as_dict(project_config.folder_config(project, "shop", ""))
    assert top == {"tags": ["a"], "schema": "core"}

    finance = _as_dict(project_config.folder_config(project, "shop", "finance"))
    assert finance == {"tags": ["a", "b"], "schema": "fin", "meta": {"x": 1}}

    ledger = _as_dict(
        project_config.folder_config(project, "shop", "finance/ledger")
    )
    assert ledger == {
        "tags": ["a", "b"],
        "schema": "fin",
        "meta": {"x": 1, "y": 2},
    }

    other = _as_dict(project_config.folder_config(project, "shop", "other"))
    assert other == {"tags": ["a"], "schema": "core"}

    colour_dir = _write_project(tmp_path, "shop_colour", COLOUR_YML)
    with pytest.raises(project_config.ConfigError) as excinfo:
        colour_project = project_config.load_project(colour_dir)
        project_config.folder_config(colour_project, "shop", "")
    assert "colour" in str(excinfo.value)