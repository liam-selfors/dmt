"""dmt import and dbt verbs: move models in and out of dmt."""

import argparse
import difflib
import importlib.util
import os
import sys


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, name, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _set(obj, name, value):
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

class _ParserExit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _ParserExit(status)

    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise _ParserExit(3)


def _build_parser(repo_root):
    compile_task = _load("compile-task", "compile_task", repo_root)
    dialect_registry = _load("dialect-registry", "dialect_registry", repo_root)

    parser = _Parser(prog="dmt", allow_abbrev=False)
    verbs = parser.add_subparsers(dest="verb", required=True)

    imp = verbs.add_parser("import", allow_abbrev=False)
    imp_sub = imp.add_subparsers(dest="sub", required=True)

    wh = imp_sub.add_parser("warehouse", allow_abbrev=False)
    compile_task.add_common_arguments(wh)
    wh.add_argument("--schema", action="append", required=True, metavar="S",
                    help="Schema to import (repeatable)")
    wh.add_argument("--out", required=True, metavar="DIR",
                    help="Directory for the model files, relative to the project directory")
    wh.add_argument("--overwrite", action="store_true",
                    help="Replace files that already exist")
    wh.add_argument("--fold-case", choices=["lower", "preserve"], default=None,
                    help="Name case: lower or preserve (default: lower on Snowflake and Oracle, else preserve)")
    wh.add_argument("--no-constraint-names", action="store_true",
                    help="Leave constraint and index names out of the model files")

    ddl = imp_sub.add_parser("ddl", allow_abbrev=False)
    compile_task.add_common_arguments(ddl)
    ddl.add_argument("--dialect", required=True, metavar="TYPE",
                     choices=list(dialect_registry.adapter_types()),
                     help="SQL dialect of the files, as an adapter type")
    ddl.add_argument("--out", required=True, metavar="DIR",
                     help="Directory for the model files, relative to the project directory")
    ddl.add_argument("--default-schema", default="public", metavar="S",
                     help="Schema for tables that name none (default: public)")
    ddl.add_argument("--overwrite", action="store_true",
                     help="Replace files that already exist")
    ddl.add_argument("files", nargs="+", metavar="FILE",
                     help="DDL file to import (one or more)")

    dbt = verbs.add_parser("dbt", allow_abbrev=False)
    dbt_sub = dbt.add_subparsers(dest="sub", required=True)

    exp = dbt_sub.add_parser("export", allow_abbrev=False)
    compile_task.add_common_arguments(exp)
    exp.add_argument("--out", required=True, metavar="DIR",
                     help="Directory for the dbt YAML files")
    exp.add_argument("--contracts", action="store_true",
                     help="Also write model contracts with enforced column types and constraints")
    exp.add_argument("--no-dbt-utils", action="store_true",
                     help="Use only dbt's builtin tests, never dbt_utils tests")
    exp.add_argument("--overwrite", action="store_true",
                     help="Replace files that already exist")
    exp.add_argument("--check", action="store_true",
                     help="Write nothing; exit 1 with a diff when any file under DIR differs from what dmt would write")

    lin = dbt_sub.add_parser("lineage", allow_abbrev=False)
    compile_task.add_common_arguments(lin)
    lin.add_argument("--dbt-manifest", required=True, metavar="FILE",
                     help="The dbt manifest.json to read")

    return parser


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _relation_key(node):
    parts = [_get(node, "database"), _get(node, "schema"), _get(node, "name")]
    return ".".join(p for p in parts if p).lower()


def _convert_and_write(catalog, dialect, fold_case, no_names, out_dir, overwrite, repo_root):
    reverse_engineer = _load("reverse-engineer", "reverse_engineer", repo_root)
    for line in reverse_engineer.skipped_tables(catalog):
        print("warning: %s" % line, file=sys.stderr)
    caps = _get(dialect, "capabilities")
    fk_default = _get(_get(caps, "defaults"), "foreign_key")
    fk_modes = _get(_get(caps, "modes"), "foreign_key")
    fk_enforcement = "native" if fk_default != "native" and "native" in fk_modes else None
    files = reverse_engineer.to_model_files(
        catalog,
        fold_case=fold_case,
        keep_constraint_names=False if no_names else bool(_get(caps, "constraint_names")),
        foreign_key_enforcement=fk_enforcement,
        keep_index_names=not no_names,
    )
    paths = reverse_engineer.write_model_files(files, out_dir, overwrite=overwrite)
    for path in paths:
        print(path)
    print("Imported %d table(s)" % len(paths))
    return 0


def _default_fold_case(adapter_type):
    return "lower" if adapter_type in ("snowflake", "oracle") else "preserve"


def _compile(args, repo_root):
    compile_task = _load("compile-task", "compile_task", repo_root)
    ctx = compile_task.build_context(args, repo_root=repo_root)
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    compile_task.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
    return ctx, outcome


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _import_warehouse(args, repo_root):
    compile_task = _load("compile-task", "compile_task", repo_root)
    connectors = _load("connectors", "connectors", repo_root)
    introspector = _load("catalog-introspector", "catalog_introspector", repo_root)
    ctx = compile_task.build_context(args, repo_root=repo_root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    with connectors.connect(target, repo_root=repo_root) as conn:
        catalog = introspector.introspect(
            conn, dialect, list(args.schema),
            database=_get(target, "database"), repo_root=repo_root)
    fold_case = args.fold_case or _default_fold_case(_get(target, "type"))
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    return _convert_and_write(catalog, dialect, fold_case, args.no_constraint_names,
                              out_dir, args.overwrite, repo_root)


def _import_ddl(args, repo_root):
    compile_task = _load("compile-task", "compile_task", repo_root)
    ddl_importer = _load("ddl-importer", "ddl_importer", repo_root)
    dialect_registry = _load("dialect-registry", "dialect_registry", repo_root)
    ctx = compile_task.build_context(args, needs_target=False, repo_root=repo_root)

    merged = None
    nodes = {}
    uid_by_key = {}
    for file_name in args.files:
        with open(file_name, encoding="utf-8") as fh:
            text = fh.read()
        result = ddl_importer.import_ddl(text, args.dialect,
                                         default_schema=args.default_schema,
                                         repo_root=repo_root)
        catalog = _get(result, "catalog")
        for warning in _get(result, "warnings"):
            print("warning: %s" % warning, file=sys.stderr)
        if merged is None:
            merged = catalog
        for uid, node in _get(catalog, "nodes").items():
            key = _relation_key(node)
            if key in uid_by_key:
                print("warning: table %s is defined again in %s; the later definition "
                      "replaces the earlier one" % (key, file_name), file=sys.stderr)
                del nodes[uid_by_key[key]]
            uid_by_key[key] = uid
            nodes[uid] = node
    _set(merged, "nodes", nodes)

    dialect = dialect_registry.get_dialect(args.dialect, repo_root=repo_root)
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    return _convert_and_write(merged, dialect, _default_fold_case(args.dialect), False,
                              out_dir, args.overwrite, repo_root)


def _dbt_export(args, repo_root):
    dbt_exporter = _load("dbt-exporter", "dbt_exporter", repo_root)
    ctx, outcome = _compile(args, repo_root)
    if not _get(outcome, "ok"):
        return 1
    files = dbt_exporter.export(_get(outcome, "manifest"), _get(ctx, "dialect"),
                                contracts=args.contracts,
                                dbt_utils=not args.no_dbt_utils,
                                repo_root=repo_root)
    targets = [(os.path.join(args.out, rel), text) for rel, text in files.items()]

    if args.check:
        differs = False
        for path, text in targets:
            current = ""
            if os.path.exists(path):
                with open(path, encoding="utf-8", newline="") as fh:
                    current = fh.read()
            if current != text:
                differs = True
                diff = difflib.unified_diff(current.splitlines(keepends=True),
                                            text.splitlines(keepends=True),
                                            fromfile=path,
                                            tofile=path + " (expected)")
                sys.stdout.write("".join(diff))
                print("%s is out of date" % path, file=sys.stderr)
        if not differs:
            print("dbt files are up to date")
            return 0
        print("run dmt dbt export --overwrite to regenerate", file=sys.stderr)
        return 1

    if not args.overwrite:
        existing = [path for path, _ in targets if os.path.exists(path)]
        if existing:
            for path in existing:
                print("error: %s already exists; use --overwrite to replace it" % path,
                      file=sys.stderr)
            return 1
    for path, text in targets:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        print(path)
    return 0


def _dbt_lineage(args, repo_root):
    dbt_importer = _load("dbt-importer", "dbt_importer", repo_root)
    _ctx, outcome = _compile(args, repo_root)
    if not _get(outcome, "ok"):
        return 1
    lineage = dbt_importer.read_dbt_manifest(args.dbt_manifest)
    entities = {uid: node for uid, node in _get(_get(outcome, "manifest"), "nodes").items()
                if uid.startswith("entity.")}
    keys = {uid: _relation_key(node) for uid, node in entities.items()}
    links = dbt_importer.link(lineage, sorted(set(keys.values())))
    for uid in sorted(entities):
        entry = links.get(keys[uid])
        sources = list(_get(entry, "sources") or [])
        models = list(_get(entry, "models") or [])
        if not sources and not models:
            continue
        print("%s: %d source(s), %d model(s)"
              % (_get(entities[uid], "name"), len(sources), len(models)))
        for model_id in models:
            print("  %s" % model_id)
    return 0


_VERBS = {
    ("import", "warehouse"): _import_warehouse,
    ("import", "ddl"): _import_ddl,
    ("dbt", "export"): _dbt_export,
    ("dbt", "lineage"): _dbt_lineage,
}


def _is_connection_failed(exc):
    return any(cls.__name__ == "ConnectionFailed" for cls in type(exc).__mro__)


def main(argv, *, repo_root=None):
    try:
        parser = _build_parser(repo_root)
        try:
            args = parser.parse_args(list(argv))
        except _ParserExit as exc:
            return exc.status
        return _VERBS[(args.verb, args.sub)](args, repo_root)
    except Exception as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 4 if _is_connection_failed(exc) else 1
