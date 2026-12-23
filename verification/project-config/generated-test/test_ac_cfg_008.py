# hotdocs-criterion: sha256:e177bf626f161d1697ce8c3133b94a3e0a11896a8bee0f53b080279f9472293b
"""AC-CFG-008: bare (null-valued) optional top-level keys in dmt_project.yml
take their defaults, exactly as if they were omitted (R-CFG-001)."""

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


def _write_project(directory, text):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "dmt_project.yml").write_text(text, encoding="utf-8")
    return str(directory)


def test_bare_optional_keys_take_defaults(tmp_path):
    minimal_text = "name: shop\nconfig-version: 1\n"
    bare_text = minimal_text + "".join(key + ":\n" for key in BARE_KEYS)

    bare_dir = _write_project(tmp_path / "bare", bare_text)
    minimal_dir = _write_project(tmp_path / "minimal", minimal_text)

    bare = project_config.load_project(bare_dir)
    minimal = project_config.load_project(minimal_dir)

    for name in FIELDS:
        if name == "project_dir":
            continue
        got = field(bare, name)
        expected = field(minimal, name)
        assert got == expected, (
            "field " + repr(name) + ": bare-key project gave " + repr(got)
            + " but minimal project gave " + repr(expected)
        )