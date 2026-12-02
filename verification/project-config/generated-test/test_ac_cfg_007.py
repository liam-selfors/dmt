# hotdocs-criterion: sha256:015e5ed51d71fee465cadc1651868945c1923eaf5b05c1a53fbbc9a1baee3339
import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


BASE_LINES = [
    "name: shop",
    "config-version: 1",
]


def _models_block(extra_top_lines):
    lines = [
        "models:",
        "  shop:",
        '    "+tags":',
        "      - a",
        '    "+schema": core',
    ]
    lines.extend(extra_top_lines)
    lines.extend([
        "    finance:",
        '      "+tags":',
        "        - b",
        "        - a",
        '      "+schema": fin',
        '      "+meta":',
        "        x: 1",
        "      ledger:",
        '        "+meta":',
        "          y: 2",
    ])
    return lines


def _write_project(project_dir, extra_top_lines):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "models").mkdir(exist_ok=True)
    lines = list(BASE_LINES) + _models_block(extra_top_lines)
    (project_dir / "dmt_project.yml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return project_dir


def test_ac_cfg_007_folder_config_merges_and_rejects_unknown_key(tmp_path):
    project_dir = _write_project(tmp_path / "shop", [])
    project = project_config.load_project(str(project_dir))

    top = project_config.folder_config(project, "shop", "")
    finance = project_config.folder_config(project, "shop", "finance")
    ledger = project_config.folder_config(project, "shop", "finance/ledger")
    other = project_config.folder_config(project, "shop", "other")

    assert top == {"tags": ["a"], "schema": "core"}
    assert finance == {"tags": ["a", "b"], "schema": "fin", "meta": {"x": 1}}
    assert ledger == {"tags": ["a", "b"], "schema": "fin", "meta": {"x": 1, "y": 2}}
    assert other == {"tags": ["a"], "schema": "core"}


def test_ac_cfg_007_unknown_plus_key_raises_config_error(tmp_path):
    project_dir = _write_project(tmp_path / "shop_bad", ['    "+colour": red'])

    with pytest.raises(project_config.ConfigError) as excinfo:
        project = project_config.load_project(str(project_dir))
        project_config.folder_config(project, "shop", "")

    err = excinfo.value
    text = str(err) + " " + str(field(err, "message"))
    assert "colour" in text