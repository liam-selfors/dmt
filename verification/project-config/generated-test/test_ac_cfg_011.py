# hotdocs-criterion: sha256:848ff26880f6bd891090c5bb0b2993e34da5e77805a579642dc2124a06a89f78
import pytest

import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_project(project_dir, extra=""):
    text = "name: shop\nconfig-version: 1\n" + extra
    (project_dir / "dmt_project.yml").write_text(text, encoding="utf-8")


def normalize_postgres(pg):
    exts = field(pg, "extensions")
    return {
        "extensions": [
            {"name": field(e, "name"), "schema": field(e, "schema")} for e in exts
        ]
    }


def test_postgres_extensions_normalized(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    write_project(
        proj,
        "postgres:\n"
        "  extensions:\n"
        "    - pg_trgm\n"
        "    - name: postgis\n"
        "      schema: ext\n",
    )
    cfg = project_config.load_project(str(proj))
    pg = field(cfg, "postgres")
    assert normalize_postgres(pg) == {
        "extensions": [
            {"name": "pg_trgm", "schema": None},
            {"name": "postgis", "schema": "ext"},
        ]
    }


def test_postgres_absent_gives_empty_extensions(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    write_project(proj)
    cfg = project_config.load_project(str(proj))
    pg = field(cfg, "postgres")
    assert normalize_postgres(pg) == {"extensions": []}


@pytest.mark.parametrize(
    "snippet",
    [
        "postgres:\n  - pg_trgm\n",
        "postgres:\n  extension:\n    - x\n",
        "postgres:\n  extensions:\n    - schema: ext\n",
        "postgres:\n  extensions:\n    - \"\"\n",
        "postgres:\n  extensions:\n    - a\n    - A\n",
    ],
    ids=["not-mapping", "unknown-key", "entry-no-name", "empty-name", "duplicate-ci"],
)
def test_invalid_postgres_raises_config_error(tmp_path, snippet):
    proj = tmp_path / "proj"
    proj.mkdir()
    write_project(proj, snippet)
    with pytest.raises(project_config.ConfigError) as excinfo:
        project_config.load_project(str(proj))
    assert "dmt_project.yml" in str(excinfo.value)