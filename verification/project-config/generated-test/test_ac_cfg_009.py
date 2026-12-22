# hotdocs-criterion: sha256:9952fd2e50c0c8cd14c8f6d6611d3b698e6167e3dead365738e0251762e72a40
import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROJECT_YML = (
    "name: shop\n"
    "config-version: 1\n"
    "models:\n"
    "  shop:\n"
    "    +tags: [\"top\"]\n"
    "    off:\n"
    "      +tags: [\"a\"]\n"
    "    2024:\n"
    "      +tags: [\"b\"]\n"
    "    \"2025\":\n"
    "      +tags: [\"c\"]\n"
)


def test_ac_cfg_009_non_string_keys_are_ignored(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(PROJECT_YML, encoding="utf-8")
    (project_dir / "models").mkdir()

    project = project_config.load_project(str(project_dir))

    expected = {
        "": ["top"],
        "off": ["top"],
        "2024": ["top"],
        "2025": ["top", "c"],
    }

    for rel_dir, want in expected.items():
        cfg = project_config.folder_config(project, "shop", rel_dir)
        tags = field(cfg, "tags")
        assert list(tags) == want, (rel_dir, tags)