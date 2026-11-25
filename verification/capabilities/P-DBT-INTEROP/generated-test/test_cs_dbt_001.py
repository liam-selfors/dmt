# hotdocs-criterion: sha256:23f67bd4e2511dea625e976d756cdeda721670cbb9527afa7f73453e7a517a39
import importlib.util
import re
import sys
from pathlib import Path

import interop_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_compile_task():
    gen = next(p for p in Path(interop_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "compile-task"
    flat = base / "compile_task.py"
    path = flat if flat.is_file() else base / "compile_task" / "__init__.py"
    existing = sys.modules.get("compile_task")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "compile_task")


MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: full_name\n"
    "        type: string\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
)


def _write_project(project):
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(project / "dev.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "models").mkdir()
    (project / "models" / "shop.yml").write_text(MODEL)


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _find_item_block(lines, name, start=0, end=None):
    """Return lines of the YAML list item '- name: <name>' (and its body)."""
    if end is None:
        end = len(lines)
    pat = re.compile(r"^(\s*)-\s+name:\s*['\"]?" + re.escape(name) + r"['\"]?\s*$")
    for i in range(start, end):
        m = pat.match(lines[i])
        if not m:
            continue
        ind = len(m.group(1))
        j = i + 1
        while j < end:
            ln = lines[j]
            if ln.strip() == "":
                j += 1
                continue
            li = _indent(ln)
            if li < ind:
                break
            if li == ind and ln.lstrip().startswith("- "):
                break
            if li == ind and not ln.lstrip().startswith("- "):
                # a sibling key of the parent mapping at the same indentation
                break
            j += 1
        return i, j
    return None


def test_cs_dbt_001_sources_yaml_has_relationship_and_key_tests(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    _write_project(project)
    out = tmp_path / "dbt_out"

    compile_task = _load_compile_task()
    rc = compile_task.main(
        ["compile", "--project-dir", str(project), "--profiles-dir", str(project)]
    )
    assert rc == 0, "compile failed with exit code " + repr(rc)

    rc = interop_task.main(
        [
            "dbt",
            "export",
            "--out",
            str(out),
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ]
    )
    assert rc == 0, "dbt export failed with exit code " + repr(rc)

    sources_file = out / "sources" / "main.yml"
    assert sources_file.is_file(), "missing " + str(sources_file) + "; found " + repr(
        sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file())
    )
    text = sources_file.read_text()
    lines = text.splitlines()

    # orders.customer_id has a relationships test to customer.customer_id
    orders = _find_item_block(lines, "orders")
    assert orders is not None, "no orders table in:\n" + text
    col = _find_item_block(lines, "customer_id", orders[0] + 1, orders[1])
    assert col is not None, "no orders.customer_id column in:\n" + text
    block = "\n".join(lines[col[0]:col[1]])
    assert "relationships" in block, block
    assert re.search(
        r"source\(\s*\\?['\"]main\\?['\"]\s*,\s*\\?['\"]customer\\?['\"]\s*\)", block
    ), block
    assert re.search(r"field:\s*['\"]?customer_id['\"]?", block), block

    # customer.customer_id has unique and not_null tests
    customer = _find_item_block(lines, "customer")
    assert customer is not None, "no customer table in:\n" + text
    ccol = _find_item_block(lines, "customer_id", customer[0] + 1, customer[1])
    assert ccol is not None, "no customer.customer_id column in:\n" + text
    cblock = "\n".join(lines[ccol[0]:ccol[1]])
    assert re.search(r"(?<![\w.])not_null(?!\w)", cblock), cblock
    assert re.search(r"(?<![\w.])unique(?!\w)", cblock), cblock