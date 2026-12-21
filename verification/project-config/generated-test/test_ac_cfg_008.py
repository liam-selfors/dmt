# hotdocs-criterion: sha256:f2f1c77e0b46549ce0676845a46151136ba3b32442011c401fede4b129c5b773
"""AC-CFG-008: bare (null-valued) optional keys in dmt_project.yml take their defaults.

Covers: R-CFG-001
"""

import dataclasses

import project_config


FIELDS = [
    "name",
    "version",
    "project_dir",
    "profile",
    "model_paths",
    "fixture_paths",
    "target_path",
    "packages_install_path",
    "vars",
    "cli_vars",
    "defaults",
    "models",
    "lint",
    "quoting",
    "on_apply_start",
    "on_apply_end",
]

BARE_KEYS = [
    "version",
    "profile",
    "model-paths",
    "fixture-paths",
    "target-path",
    "packages-install-path",
    "vars",
    "defaults",
    "models",
    "lint",
    "quoting",
    "on-apply-start",
    "on-apply-end",
]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _field_names(result):
    names = list(FIELDS)
    if dataclasses.is_dataclass(result) and not isinstance(result, type):
        for f in dataclasses.fields(result):
            if f.name not in names:
                names.append(f.name)
    elif isinstance(result, dict):
        for k in result:
            if k not in names:
                names.append(k)
    return names


def _write_project(directory, text):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "dmt_project.yml").write_text(text, encoding="utf-8")
    return str(directory)


def test_bare_optional_keys_equal_omitted_keys(tmp_path):
    minimal_text = "name: shop\nconfig-version: 1\n"
    bare_text = minimal_text + "".join(key + ":\n" for key in BARE_KEYS)

    bare_dir = _write_project(tmp_path / "bare", bare_text)
    minimal_dir = _write_project(tmp_path / "minimal", minimal_text)

    bare_result = project_config.load_project(bare_dir)
    minimal_result = project_config.load_project(minimal_dir)

    names = _field_names(minimal_result)
    for name in _field_names(bare_result):
        if name not in names:
            names.append(name)

    for name in names:
        if name == "project_dir":
            continue
        assert field(bare_result, name) == field(minimal_result, name), (
            "field " + repr(name) + " differs: "
            + repr(field(bare_result, name)) + " != "
            + repr(field(minimal_result, name))
        )

    # Sanity: the omitted-key result carries the documented defaults.
    assert field(minimal_result, "name") == "shop"
    assert field(minimal_result, "version") == "0.1.0"
    assert field(minimal_result, "profile") == "shop"
    assert field(minimal_result, "model_paths") == ["models"]
    assert field(minimal_result, "fixture_paths") == ["fixtures"]
    assert field(minimal_result, "target_path") == "target"
    assert field(minimal_result, "packages_install_path") == "dmt_packages"
    assert field(minimal_result, "vars") == {}
    assert field(minimal_result, "models") == {}
    assert field(minimal_result, "lint") == {}
    assert field(minimal_result, "quoting") == {"identifier": False}
    assert field(minimal_result, "on_apply_start") == []
    assert field(minimal_result, "on_apply_end") == []
    assert field(minimal_result, "defaults") == {
        "schema": None,
        "enforcement": "auto",
        "strict_constraints": False,
        "audit_schema": None,
        "constraint_validation": "immediate",
    }