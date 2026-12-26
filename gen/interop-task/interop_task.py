"""dmt interop verbs: import warehouse, import ddl, dbt export, dbt lineage."""

import argparse
import copy
import difflib
import importlib.util
import os
import sys

_SNAKE_FOLD = ("snowflake", "oracle")


# --------------------------------------------------------------------------
# Dependency loading
# --------------------------------------------------------------------------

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
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, name, "__init__.py")
    is_pkg = os.path.isfile(pkg_init)
    path = pkg_init if is_pkg else os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path,
        submodule_search_locations=[os.path.dirname(pkg_init)] if is_pkg else None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# --------------------------------------------------------------------------
# Argument parsing
# --------------------------------------------------------------------------

def _build_parser(compile_task, adapter_types):
    parser = argparse.ArgumentParser(prog="dmt", allow_abbrev=False)
    verbs = parser.add_subparsers(dest="verb", required=True)

    imp = verbs.add_parser("import", allow_abbrev=False)
    imp_sub = imp.add_subparsers(dest="subcommand", required=True)

    wh = imp_sub.add_parser(
        "warehouse", allow_abbrev=False,
        help="Write model files for the tables of a database target")
    compile_task.add_common_arguments(wh)
    wh.add_argument("--schema", metavar="S", action="append", required=True,
                    help="Schema to import (repeatable)")
    wh.add_argument("--out", metavar="DIR", required=True,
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
    compile_task.add_common_arguments(ddl)
    ddl.add_argument("--dialect", metavar="TYPE", required=True, choices=adapter_types,
                     help="SQL dialect of the files, as an adapter type")
    ddl.add_argument("--out", metavar="DIR", required=True,
                     help="Directory for the model files, relative to the project directory")
    ddl.add_argument("--default-schema", metavar="S", default="public",
                     help="Schema for tables that name none (default: public)")
    ddl.add_argument("--overwrite", action="store_true",
                     help="Replace files that already exist")
    ddl.add_argument("files", metavar="FILE", nargs="+",
                     help="DDL file to import (one or more)")

    dbt = verbs.add_parser("dbt", allow_abbrev=False)
    dbt_sub = dbt.add_subparsers(dest="subcommand", required=True)

    exp = dbt_sub.add_parser(
        "export", allow_abbrev=False,
        help="Write dbt YAML (sources and tests) for the model")
    compile_task.add_common_arguments(exp)
    exp.add_argument("--out", metavar="DIR", required=True,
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
    compile_task.add_common_arguments(lin)
    lin.add_argument("--dbt-manifest", metavar="FILE", required=True,
                     help="The dbt manifest.json to read")

    return parser


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def _relation_key(node):
    parts = []
    database = _get(node, "database")
    if database:
        parts.append(database)
    parts.append(_get(node, "schema"))
    parts.append(_get(node, "name"))
    return ".".join(parts).lower()


def _conversion_options(dialect, no_constraint_names):
    caps = _get(dialect, "capabilities")
    defaults = _get(caps, "defaults")
    modes = _get(caps, "modes")
    fk_enforcement = None
    if defaults["foreign_key"] != "native" and "native" in modes["foreign_key"]:
        fk_enforcement = "native"
    if no_constraint_names:
        keep_constraint_names = False
        keep_index_names = False
    else:
        keep_constraint_names = bool(_get(caps, "constraint_names"))
        keep_index_names = True
    return keep_constraint_names, keep_index_names, fk_enforcement


def _convert_and_write(reverse_engineer, catalog, dialect, fold_case,
                       no_constraint_names, out_dir, overwrite):
    keep_cn, keep_ix, fk_enf = _conversion_options(dialect, no_constraint_names)
    files = reverse_engineer.to_model_files(
        catalog, fold_case=fold_case, keep_constraint_names=keep_cn,
        foreign_key_enforcement=fk_enf, keep_index_names=keep_ix)
    written = reverse_engineer.write_model_files(files, out_dir, overwrite=overwrite)
    for path in written:
        print(path)
    print("Imported %d table(s)" % len(written))


def _compile(compile_task, args, repo_root):
    ctx = compile_task.build_context(args, repo_root=repo_root)
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    compile_task.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
    if not _get(outcome, "ok"):
        return ctx, None
    return ctx, _get(outcome, "manifest")


# --------------------------------------------------------------------------
# Verbs
# --------------------------------------------------------------------------

def _import_warehouse(args, compile_task, repo_root):
    connectors = _load("connectors", "connectors", repo_root)
    introspector = _load("catalog-introspector", "catalog_introspector", repo_root)
    reverse_engineer = _load("reverse-engineer", "reverse_engineer", repo_root)

    ctx = compile_task.build_context(args, repo_root=repo_root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    try:
        conn = connectors.connect(target, repo_root=repo_root)
    except connectors.ConnectionFailed as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 4
    with conn:
        catalog = introspector.introspect(
            conn, dialect, list(args.schema),
            database=_get(target, "database"), repo_root=repo_root)

    fold_case = args.fold_case
    if fold_case is None:
        fold_case = "lower" if _get(target, "type") in _SNAKE_FOLD else "preserve"

    for line in reverse_engineer.skipped_tables(catalog):
        print("warning: %s" % line, file=sys.stderr)

    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    _convert_and_write(reverse_engineer, catalog, dialect, fold_case,
                       args.no_constraint_names, out_dir, args.overwrite)

    for line in reverse_engineer.installed_extensions(catalog):
        print("note: %s" % line, file=sys.stderr)
    return 0


def _import_ddl(args, compile_task, dialect_registry, repo_root):
    ddl_importer = _load("ddl-importer", "ddl_importer", repo_root)
    reverse_engineer = _load("reverse-engineer", "reverse_engineer", repo_root)

    ctx = compile_task.build_context(args, needs_target=False, repo_root=repo_root)

    warnings = []
    merged = {}
    first_catalog = None
    for file_name in args.files:
        with open(file_name, encoding="utf-8") as fh:
            text = fh.read()
        result = ddl_importer.import_ddl(
            text, args.dialect, default_schema=args.default_schema, repo_root=repo_root)
        catalog = _get(result, "catalog")
        if first_catalog is None:
            first_catalog = catalog
        warnings.extend(_get(result, "warnings"))
        for uid, node in _get(catalog, "nodes").items():
            key = _relation_key(node)
            if key in merged:
                warnings.append(
                    "table %s is defined again in %s; the later definition "
                    "replaces the earlier one" % (key, file_name))
            merged[key] = (uid, node)

    nodes = {uid: node for uid, node in merged.values()}
    if isinstance(first_catalog, dict):
        catalog = dict(first_catalog)
        catalog["nodes"] = nodes
    else:
        catalog = copy.copy(first_catalog)
        catalog.nodes = nodes

    for text in warnings:
        print("warning: %s" % text, file=sys.stderr)

    dialect = dialect_registry.get_dialect(args.dialect, repo_root=repo_root)
    fold_case = "lower" if args.dialect in _SNAKE_FOLD else "preserve"
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    _convert_and_write(reverse_engineer, catalog, dialect, fold_case,
                       False, out_dir, args.overwrite)
    return 0


def _dbt_export(args, compile_task, repo_root):
    dbt_exporter = _load("dbt-exporter", "dbt_exporter", repo_root)
    ctx, manifest = _compile(compile_task, args, repo_root)
    if manifest is None:
        return 1
    files = dbt_exporter.export(
        manifest, _get(ctx, "dialect"), contracts=args.contracts,
        dbt_utils=not args.no_dbt_utils, repo_root=repo_root)
    targets = [(os.path.join(args.out, rel), text) for rel, text in files.items()]

    if args.check:
        differs = False
        for path, text in targets:
            current = ""
            if os.path.exists(path):
                with open(path, encoding="utf-8") as fh:
                    current = fh.read()
            if current != text:
                differs = True
                diff = difflib.unified_diff(
                    current.splitlines(keepends=True), text.splitlines(keepends=True),
                    fromfile=path, tofile=path + " (expected)")
                sys.stdout.write("".join(diff))
                print("%s is out of date" % path, file=sys.stderr)
        if differs:
            print("run dmt dbt export --overwrite to regenerate", file=sys.stderr)
            return 1
        print("dbt files are up to date")
        return 0

    if not args.overwrite:
        existing = [path for path, _ in targets if os.path.exists(path)]
        if existing:
            for path in existing:
                print("error: %s already exists; use --overwrite to replace it" % path,
                      file=sys.stderr)
            return 1

    for path, text in targets:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        print(path)
    return 0


def _dbt_lineage(args, compile_task, repo_root):
    dbt_importer = _load("dbt-importer", "dbt_importer", repo_root)
    _ctx, manifest = _compile(compile_task, args, repo_root)
    if manifest is None:
        return 1
    lineage = dbt_importer.read_dbt_manifest(args.dbt_manifest)
    nodes = _get(manifest, "nodes")
    entities = sorted(uid for uid in nodes if uid.startswith("entity."))
    keys = {uid: _relation_key(nodes[uid]) for uid in entities}
    links = dbt_importer.link(lineage, sorted(set(keys.values())))
    for uid in entities:
        entry = links[keys[uid]]
        sources = _get(entry, "sources")
        models = _get(entry, "models")
        if sources:
            print("%s: %d source(s), %d model(s)"
                  % (_get(nodes[uid], "name"), len(sources), len(models)))
            for model_id in models:
                print("  %s" % model_id)
    return 0


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def main(argv, *, repo_root=None):
    try:
        compile_task = _load("compile-task", "compile_task", repo_root)
        dialect_registry = _load("dialect-registry", "dialect_registry", repo_root)
        parser = _build_parser(compile_task, list(dialect_registry.adapter_types()))
        try:
            args = parser.parse_args(list(argv))
        except SystemExit as exc:
            return 0 if exc.code == 0 else 3

        if args.verb == "import":
            if args.subcommand == "warehouse":
                return _import_warehouse(args, compile_task, repo_root)
            return _import_ddl(args, compile_task, dialect_registry, repo_root)
        if args.subcommand == "export":
            return _dbt_export(args, compile_task, repo_root)
        return _dbt_lineage(args, compile_task, repo_root)
    except Exception as exc:  # noqa: BLE001 - R-ITASK-001: nothing escapes main
        print("error: %s" % exc, file=sys.stderr)
        return 1
