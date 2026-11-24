# hotdocs-criterion: sha256:86bd3deae5c77769530eeadd1499eb16ca1e9e3747daf322c9fc399581a5a67a
import sys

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
        "_LOG = " + repr(str(log_path)) + "\n"
        "_SLUG = " + repr(slug) + "\n"
        "with open(_LOG, 'a') as _f:\n"
        "    _f.write('load ' + _SLUG + '\\n')\n"
        "\n"
        "\n"
        "def dialect(variant=None, *, quoting=False, repo_root=None):\n"
        "    with open(_LOG, 'a') as f:\n"
        "        f.write('call ' + _SLUG + ' ' + repr(variant) + ' ' + repr(quoting) + '\\n')\n"
        "    return {'variant': variant, 'quoting': quoting, 'repo_root': repo_root, 'slug': _SLUG}\n"
    )


def test_get_dialect_loads_only_needed_dialects_with_variants(tmp_path):
    repo_root = tmp_path / "repo"
    log_path = tmp_path / "fake_log.txt"
    log_path.write_text("")

    module_names = [s.replace("-", "_") for s in SLUGS]
    for slug, module_name in zip(SLUGS, module_names):
        d = repo_root / "gen" / slug
        d.mkdir(parents=True)
        (d / (module_name + ".py")).write_text(_fake_source(slug, log_path))

    saved = {name: sys.modules[name] for name in module_names if name in sys.modules}
    try:
        pg = dialect_registry.get_dialect("postgres", quoting=True, repo_root=str(repo_root))
        syn = dialect_registry.get_dialect("synapse", quoting=True, repo_root=str(repo_root))
        fab = dialect_registry.get_dialect("fabric", quoting=True, repo_root=str(repo_root))
    finally:
        for name in module_names:
            if name in saved:
                sys.modules[name] = saved[name]
            else:
                sys.modules.pop(name, None)

    assert field(pg, "slug") == "dialect-postgres"
    assert field(pg, "variant") is None
    assert field(pg, "quoting") is True

    assert field(syn, "slug") == "dialect-tsql"
    assert field(syn, "variant") == "synapse"
    assert field(syn, "quoting") is True

    assert field(fab, "slug") == "dialect-tsql"
    assert field(fab, "variant") == "fabric"
    assert field(fab, "quoting") is True

    lines = [ln for ln in log_path.read_text().splitlines() if ln.strip()]
    loaded = {ln.split(" ", 1)[1] for ln in lines if ln.startswith("load ")}
    assert loaded == {"dialect-postgres", "dialect-tsql"}

    calls = [ln for ln in lines if ln.startswith("call ")]
    assert calls == [
        "call dialect-postgres None True",
        "call dialect-tsql 'synapse' True",
        "call dialect-tsql 'fabric' True",
    ]