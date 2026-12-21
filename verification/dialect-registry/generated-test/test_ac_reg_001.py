# hotdocs-criterion: sha256:e03aa90d2927dadb3fb7e789e8ad0a7f3b09acb60405b207bc2adf91f8cb3567
import sys
from pathlib import Path

import dialect_registry


SLUGS = [
    "dialect-postgres",
    "dialect-duckdb",
    "dialect-snowflake",
    "dialect-bigquery",
    "dialect-redshift",
    "dialect-databricks",
    "dialect-oracle",
    "dialect-tsql",
]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fake_source(slug, log_path):
    return (
        "SLUG = " + repr(slug) + "\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "\n"
        "with open(LOG, 'a', encoding='utf-8') as _fh:\n"
        "    _fh.write('load ' + SLUG + '\\n')\n"
        "\n"
        "\n"
        "def dialect(variant=None, *, quoting=False, repo_root=None):\n"
        "    with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "        fh.write('call ' + SLUG + ' ' + repr(variant) + '\\n')\n"
        "    return {'variant': variant, 'quoting': quoting,\n"
        "            'repo_root': repo_root, 'slug': SLUG}\n"
    )


def _same_path(a, b):
    return Path(str(a)).resolve() == Path(str(b)).resolve()


def test_ac_reg_001(tmp_path, monkeypatch):
    repo_root = tmp_path / "repo"
    log_path = tmp_path / "fake_dialects.log"
    log_path.write_text("", encoding="utf-8")

    for slug in SLUGS:
        module_name = slug.replace("-", "_")
        # Ensure no stale module of the same name is reused, and restore afterwards.
        monkeypatch.delitem(sys.modules, module_name, raising=False)
        d = repo_root / "gen" / slug
        d.mkdir(parents=True)
        (d / (module_name + ".py")).write_text(
            _fake_source(slug, log_path), encoding="utf-8"
        )

    pg = dialect_registry.get_dialect(
        "postgres", quoting=True, repo_root=str(repo_root)
    )
    syn = dialect_registry.get_dialect(
        "synapse", quoting=True, repo_root=str(repo_root)
    )
    fab = dialect_registry.get_dialect(
        "fabric", quoting=True, repo_root=str(repo_root)
    )

    assert field(pg, "slug") == "dialect-postgres"
    assert field(pg, "variant") is None
    assert field(pg, "quoting") is True
    assert _same_path(field(pg, "repo_root"), repo_root)

    assert field(syn, "slug") == "dialect-tsql"
    assert field(syn, "variant") == "synapse"
    assert field(syn, "quoting") is True
    assert _same_path(field(syn, "repo_root"), repo_root)

    assert field(fab, "slug") == "dialect-tsql"
    assert field(fab, "variant") == "fabric"
    assert field(fab, "quoting") is True
    assert _same_path(field(fab, "repo_root"), repo_root)

    lines = [
        line for line in log_path.read_text(encoding="utf-8").splitlines() if line
    ]
    loaded = {line[len("load "):] for line in lines if line.startswith("load ")}
    assert loaded == {"dialect-postgres", "dialect-tsql"}

    calls = [line for line in lines if line.startswith("call ")]
    assert calls == [
        "call dialect-postgres None",
        "call dialect-tsql 'synapse'",
        "call dialect-tsql 'fabric'",
    ]