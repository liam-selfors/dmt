# hotdocs-criterion: sha256:0c3b6e0537105495aeb1d0bea691e14ddda451470fe46d3ea8c0a1575319006b
import importlib.util
import sys
from pathlib import Path

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    for p in Path(model_compiler.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return Path.cwd() / "gen"


def _load_project_config():
    base = _gen_dir() / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


PROJECT_YML = (
    "name: shop\n"
    "config-version: 1\n"
    "models:\n"
    "  shop:\n"
    "    finance:\n"
    "      +schema: fin\n"
    "      +tags: [\"finance\"]\n"
    "      +enforcement: test\n"
)

ACCOUNT_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: account\n"
    "    columns:\n"
    "      - name: account_id\n"
    "        type: bigint\n"
    "      - name: label\n"
    "        type: string\n"
    "    primary_key: [account_id]\n"
)

OLD_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: old_stuff\n"
    "    enabled: false\n"
    "    columns:\n"
    "      - name: old_id\n"
    "        type: bigint\n"
    "    primary_key: [old_id]\n"
)

LEDGER_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: ledger\n"
    "    tags: [\"gl\"]\n"
    "    columns:\n"
    "      - name: ledger_id\n"
    "        type: bigint\n"
    "      - name: account_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "    primary_key: [ledger_id]\n"
    "    foreign_keys:\n"
    "      - columns: [account_id]\n"
    "        references: ref('account')\n"
)


def test_ac_comp_003_folder_config_defaults(tmp_path):
    proj = tmp_path / "shop"
    (proj / "models" / "finance").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text(PROJECT_YML)
    (proj / "models" / "account.yml").write_text(ACCOUNT_YML)
    (proj / "models" / "old_stuff.yml").write_text(OLD_YML)
    (proj / "models" / "finance" / "ledger.yml").write_text(LEDGER_YML)

    project_config = _load_project_config()
    project = project_config.load_project(str(proj))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )

    result = model_compiler.compile_project(project, target)
    diags = [str(d) for d in field(result, "diagnostics")]
    manifest = field(result, "manifest")
    assert manifest is not None, diags

    nodes = field(manifest, "nodes")

    assert "entity.shop.ledger" in nodes, list(nodes)
    ledger = nodes["entity.shop.ledger"]
    assert field(ledger, "schema") == "fin"
    assert list(field(ledger, "tags")) == ["finance", "gl"]
    fks = field(ledger, "foreign_keys")
    assert len(fks) == 1
    assert field(fks[0], "enforcement") == "test"

    assert "entity.shop.account" in nodes, list(nodes)
    account = nodes["entity.shop.account"]
    assert field(account, "schema") == "main"

    assert "entity.shop.old_stuff" not in nodes
    for uid in nodes:
        assert field(nodes[uid], "name") != "old_stuff"