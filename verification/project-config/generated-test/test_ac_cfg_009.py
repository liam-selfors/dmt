# hotdocs-criterion: sha256:076fa51fa85ce0f64374d4979a0917782096d0d79704c84ba5662b37d023c562
"""AC-CFG-009: non-string keys in the models mapping are ignored, never an error.

Covers R-CFG-007.
"""

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(project_dir):
    lines = [
        "name: shop",
        "config-version: 1",
        "models:",
        "  shop:",
        "    +tags: [top]",
        "    off:",
        "      +tags: [a]",
        "    2024:",
        "      +tags: [b]",
        '    "2025":',
        "      +tags: [c]",
    ]
    (project_dir / "dmt_project.yml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _tags(cfg):
    if isinstance(cfg, dict):
        return cfg.get("tags")
    return getattr(cfg, "tags", None)


def test_ac_cfg_009_non_string_keys_ignored(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    _write_project(project_dir)

    project = project_config.load_project(str(project_dir))

    results = {}
    for rel_dir in ["", "off", "2024", "2025"]:
        cfg = project_config.folder_config(project, "shop", rel_dir)
        results[rel_dir] = cfg

    assert list(_tags(results[""])) == ["top"]
    assert list(_tags(results["off"])) == ["top"]
    assert list(_tags(results["2024"])) == ["top"]
    assert list(_tags(results["2025"])) == ["top", "c"]