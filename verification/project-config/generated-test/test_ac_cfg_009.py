# hotdocs-criterion: sha256:28fa0301648fdb3964a8d5b63aea16613888170dfb3b3ec5079a4e83013b160f
"""AC-CFG-009: YAML keys that do not read as strings are ignored by folder_config.

Covers R-CFG-007.
"""

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(tmp_path):
    text = (
        "name: shop\n"
        "config-version: 1\n"
        "models:\n"
        "  shop:\n"
        "    +tags: [top]\n"
        "    off:\n"
        "      +tags: [a]\n"
        "    2024:\n"
        "      +tags: [b]\n"
        "    \"2025\":\n"
        "      +tags: [c]\n"
    )
    (tmp_path / "dmt_project.yml").write_text(text, encoding="utf-8")
    return str(tmp_path)


def _tags(cfg):
    if isinstance(cfg, dict):
        value = cfg.get("tags")
    else:
        value = getattr(cfg, "tags", None)
    return list(value) if value is not None else None


def test_non_string_folder_keys_are_ignored(tmp_path):
    project_dir = _write_project(tmp_path)

    project = project_config.load_project(project_dir)

    results = {}
    for rel_dir in ["", "off", "2024", "2025"]:
        cfg = project_config.folder_config(project, "shop", rel_dir)
        results[rel_dir] = _tags(cfg)

    assert results[""] == ["top"]
    assert results["off"] == ["top"]
    assert results["2024"] == ["top"]
    assert results["2025"] == ["top", "c"]


def test_project_models_mapping_loaded(tmp_path):
    project_dir = _write_project(tmp_path)

    project = project_config.load_project(project_dir)

    models = field(project, "models")
    assert "shop" in models