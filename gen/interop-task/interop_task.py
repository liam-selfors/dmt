"""dmt verbs that move models in and out of dmt: import and dbt."""

import argparse
import dataclasses
import difflib
import importlib.util
import os
import sys


_SLUGS = {
    "catalog_introspector": "catalog-introspector",
    "compile_task": "compile-task",
    "connectors": "connectors",
    "dbt_exporter": "dbt-exporter",
    "dbt_importer": "dbt-importer",
    "ddl_importer": "ddl-importer",
    "dialect_registry": "dialect-registry",
    "reverse_engineer": "reverse-engineer",
}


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


def _load(name, repo_root):
    slug = _SLUGS[name]
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, name, "__init__.py")
    is_package = os.path.isfile(pkg_init)
    path = pkg_init if is_package else os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path,
        submodule_search_locations=[os.path.dirname(path)] if is_package else None,
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

class _ParserExit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise _ParserExit(3)

    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _ParserExit(status)


def _build_parser(ct):
    parser = _Parser(prog="dmt", allow_abbrev=False)
    verbs = parser.add_subparsers(dest="verb", required=True)

    imp = verbs.add_parser("import", allow_abbrev=False)
    imp_sub = imp.add_subparsers(dest="subcommand", required=True)

    wh = imp_sub.add_parser(
        "warehouse", allow_abbrev=False,
        help="Write model files for the tables of a database target")
    ct.add_common_arguments(wh)
    wh.add_argument("--schema", action="append", required=True,
                    help="Schema to import (repeatable)")
    wh.add_argument("--out", required=True,
                    help="Directory for the model files, relative to the project directory")
    wh.add_argument("--overwrite", action="store_true",
                    help="Replace files that already exist")
    wh.add_argument("--fold-case", choices=["lower", "preserve"], default=None,
                    help="Name case: lower or preserve (default: lower on Snowflake and Oracle, else preserve)")
    wh.add_argument("--no-constraint-names", action="store_true",
                    help="Leave constraint and index names out of the model files")

    ddl = imp_sub.add_parser(
        "ddl", allow_abbrev=False,
        help="Write model files for the CREATE TABLE statements in SQL files")
    ct.add_common_arguments(ddl)
    ddl.add_argument("--dialect", required=True, metavar="TYPE",
                     help="SQL dialect of the files, as an adapter type")
    ddl.add_argument("--out", required=True,
                     help="Directory for the model files, relative to the project directory")
    ddl.add_argument("--default-schema", default="public",
                     help="Schema for tables that name none (default: public)")
    ddl.add_argument("--overwrite", action="store_true",
                     help="Replace files that already exist")
    ddl.add_argument("files", nargs="+", metavar="FILE",
                     help="DDL file to import (one or more)")

    dbt = verbs.add_parser("dbt", allow_abbrev=False)
    dbt_sub = dbt.add_subparsers(dest="subcommand", required=True)

    exp = dbt_sub.add_parser(
        "export", allow_abbrev=False,
        help="Write dbt YAML (sources and tests) for the model")
    ct.add_common_arguments(exp)
    exp.add_argument("--out", required=True,
                     help="Directory for the dbt YAML files")
    exp.add_argument("--contracts", action="store_true",
                     help="Also write model contracts with enforced column types and constraints")
    exp.add_argument("--no-dbt-utils", action="store_true",
                     help="Use only dbt's builtin tests, never dbt_utils tests")
    exp.add_argument("--overwrite", action="store_true",
                     help="Replace files that already exist")
    exp.add_argument("--check", action="store_true",
                     help="Write nothing; exit 1 with a diff when any file under DIR differs from what dmt would write")

    lin = dbt_sub.add_parser(
        "lineage", allow_abbrev=False,
        help="List the dbt sources and models linked to each entity")
    ct.add_common_arguments(lin)
    lin.add_argument("--dbt-manifest", required=True, metavar="FILE",
                     help="The dbt manifest.json to read")

    return parser, ddl


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _relation_key(node):
    parts = (_get(node, "database"), _get(node, "schema"), _get(node, "name"))
    return ".".join(str(p) for p in parts if p is not None).lower()


def _default_fold_case(adapter_type):
    return "lower" if adapter_type in ("snowflake", "oracle") else "preserve"


def _fk_enforcement(capabilities):
    defaults = _get(capabilities, "defaults")
    modes = _get(capabilities, "modes")
    if _get(defaults, "foreign_key") != "native" and "native" in _get(modes, "foreign_key"):
        return "native"
    return None


def _write_and_report(re_mod, files, out_dir, overwrite):
    written = re_mod.write_model_files(files, out_dir, overwrite=overwrite)
    for path in written:
        print(path)
    return written


def _compile(ct, args, repo_root):
    ctx = ct.build_context(args, repo_root=repo_root)
    outcome = ct.compile_context(ctx, repo_root=repo_root)
    ct.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
    return ctx, outcome


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _import_warehouse(args, ct, repo_root):
    connectors = _load("connectors", repo_root)
    ci = _load("catalog_introspector", repo_root)
    re_mod = _load("reverse_engineer", repo_root)

    ctx = ct.build_context(args, repo_root=repo_root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    adapter_type = _get(target, "type")
    capabilities = _get(dialect, "capabilities")

    with connectors.connect(target, repo_root=repo_root) as conn:
        catalog = ci.introspect(conn, dialect, list(args.schema), repo_root=repo_root)

    fold_case = args.fold_case or _default_fold_case(adapter_type)
    if args.no_constraint_names:
        keep_constraint_names = False
        keep_index_names = False
    else:
        keep_constraint_names = _get(capabilities, "constraint_names")
        keep_index_names = True

    files = re_mod.to_model_files(
        catalog,
        fold_case=fold_case,
        keep_constraint_names=keep_constraint_names,
        keep_index_names=keep_index_names,
        adapter_type=adapter_type,
        foreign_key_enforcement=_fk_enforcement(capabilities),
        repo_root=repo_root,
    )

    for line in re_mod.skipped_tables(catalog):
        print("warning: %s" % line, file=sys.stderr)
    for line in re_mod.skipped_objects(catalog, adapter_type=adapter_type, repo_root=repo_root):
        print("warning: %s" % line, file=sys.stderr)

    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    written = _write_and_report(re_mod, files, out_dir, args.overwrite)

    for line in re_mod.installed_extensions(catalog):
        print("note: %s" % line, file=sys.stderr)

    print("Imported %d table(s)" % len(written))
    return 0


def _import_ddl(args, ct, repo_root):
    di = _load("ddl_importer", repo_root)
    dr = _load("dialect_registry", repo_root)
    re_mod = _load("reverse_engineer", repo_root)

    ctx = ct.build_context(args, needs_target=False, repo_root=repo_root)
    dialect = dr.get_dialect(args.dialect, repo_root=repo_root)
    capabilities = _get(dialect, "capabilities")

    first_catalog = None
    merged = {}
    for file_name in args.files:
        with open(file_name, encoding="utf-8") as fh:
            text = fh.read()
        result = di.import_ddl(text, args.dialect,
                               default_schema=args.default_schema,
                               repo_root=repo_root)
        catalog = _get(result, "catalog")
        if first_catalog is None:
            first_catalog = catalog
        for warning in _get(result, "warnings"):
            print("warning: %s" % warning, file=sys.stderr)
        for uid, node in _get(catalog, "nodes").items():
            key = _relation_key(node)
            if key in merged:
                print("warning: table %s is defined again in %s; "
                      "the later definition replaces the earlier one" % (key, file_name),
                      file=sys.stderr)
            merged[key] = (uid, node)

    nodes = {uid: node for uid, node in merged.values()}
    if isinstance(first_catalog, dict):
        catalog = dict(first_catalog)
        catalog["nodes"] = nodes
    else:
        catalog = dataclasses.replace(first_catalog, nodes=nodes)

    files = re_mod.to_model_files(
        catalog,
        fold_case=_default_fold_case(args.dialect),
        keep_constraint_names=_get(capabilities, "constraint_names"),
        keep_index_names=True,
        foreign_key_enforcement=_fk_enforcement(capabilities),
        repo_root=repo_root,
    )

    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    written = _write_and_report(re_mod, files, out_dir, args.overwrite)
    print("Imported %d table(s)" % len(written))
    return 0


def _read_current(path):
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _dbt_export(args, ct, repo_root):
    de = _load("dbt_exporter", repo_root)

    ctx, outcome = _compile(ct, args, repo_root)
    if not _get(outcome, "ok"):
        return 1

    files = de.export(_get(outcome, "manifest"), _get(ctx, "dialect"),
                      contracts=args.contracts,
                      dbt_utils=not args.no_dbt_utils,
                      repo_root=repo_root)
    entries = [(os.path.join(args.out, rel), text) for rel, text in files.items()]

    if args.check:
        differs = False
        for path, text in entries:
            current = _read_current(path)
            if current != text:
                differs = True
                diff = difflib.unified_diff(
                    current.splitlines(keepends=True),
                    text.splitlines(keepends=True),
                    fromfile=path, tofile=path + " (expected)")
                sys.stdout.write("".join(diff))
                print("%s is out of date" % path, file=sys.stderr)
        if differs:
            print("run dmt dbt export --overwrite to regenerate", file=sys.stderr)
            return 1
        print("dbt files are up to date")
        return 0

    if not args.overwrite:
        existing = [path for path, _ in entries if os.path.exists(path)]
        if existing:
            for path in existing:
                print("error: %s already exists (use --overwrite to replace it)" % path,
                      file=sys.stderr)
            return 1

    for path, text in entries:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(path)
    return 0


def _dbt_lineage(args, ct, repo_root):
    dbi = _load("dbt_importer", repo_root)

    _ctx, outcome = _compile(ct, args, repo_root)
    if not _get(outcome, "ok"):
        return 1
    manifest = _get(outcome, "manifest")

    lineage = dbi.read_dbt_manifest(args.dbt_manifest)
    entities = []
    for uid, node in _get(manifest, "nodes").items():
        if _get(node, "resource_type") == "entity":
            entities.append((uid, node, _relation_key(node)))
    links = dbi.link(lineage, [key for _, _, key in entities])

    for uid, node, key in sorted(entities, key=lambda e: e[0]):
        entry = links[key]
        sources = _get(entry, "sources")
        models = _get(entry, "models")
        if sources or models:
            print("%s: %d source(s), %d model(s)" % (_get(node, "name"), len(sources), len(models)))
            for model_id in models:
                print("  %s" % model_id)
    return 0


_HANDLERS = {
    ("import", "warehouse"): _import_warehouse,
    ("import", "ddl"): _import_ddl,
    ("dbt", "export"): _dbt_export,
    ("dbt", "lineage"): _dbt_lineage,
}


def _is_connection_failed(exc):
    return any(cls.__name__ == "ConnectionFailed" for cls in type(exc).__mro__)


def main(argv, *, repo_root=None):
    try:
        ct = _load("compile_task", repo_root)
        parser, ddl_parser = _build_parser(ct)
        try:
            args = parser.parse_args(list(argv))
            if args.subcommand == "ddl":
                dr = _load("dialect_registry", repo_root)
                if args.dialect not in dr.adapter_types():
                    ddl_parser.error("argument --dialect: unknown adapter type %r" % args.dialect)
        except _ParserExit as exc:
            return exc.status
        return _HANDLERS[(args.verb, args.subcommand)](args, ct, repo_root)
    except Exception as exc:  # no exception escapes main
        print("error: %s" % exc, file=sys.stderr)
        return 4 if _is_connection_failed(exc) else 1
