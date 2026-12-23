"""Interop task: the dmt import and dbt verbs."""

import argparse
import copy
import difflib
import importlib.util
import os
import sys


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, name, repo_root):
    base = os.path.join(repo_root or _tool_root(), "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    real = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == real:
        return existing
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class _UsageError(Exception):
    pass


class _HelpShown(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise _UsageError(message)

    def exit(self, status=0, message=None):
        raise _HelpShown()


_HELP_OUT_IMPORT = "Directory for the model files, relative to the project directory"
_HELP_OVERWRITE = "Replace files that already exist"


def _build_parser(compile_task, adapter_types):
    parser = _Parser(prog="dmt", allow_abbrev=False)
    verbs = parser.add_subparsers(dest="verb", required=True)

    imp = verbs.add_parser("import", allow_abbrev=False)
    imp_sub = imp.add_subparsers(dest="subcommand", required=True)

    wh = imp_sub.add_parser("warehouse", allow_abbrev=False)
    compile_task.add_common_arguments(wh)
    wh.add_argument("--schema", action="append", required=True, metavar="S",
                    help="Schema to import (repeatable)")
    wh.add_argument("--out", required=True, metavar="DIR", help=_HELP_OUT_IMPORT)
    wh.add_argument("--overwrite", action="store_true", help=_HELP_OVERWRITE)
    wh.add_argument("--fold-case", choices=["lower", "preserve"], default=None,
                    help="Name case: lower or preserve (default: lower on Snowflake and Oracle, else preserve)")
    wh.add_argument("--no-constraint-names", action="store_true",
                    help="Leave constraint names out of the model files")
    wh.set_defaults(func=_import_warehouse)

    ddl = imp_sub.add_parser("ddl", allow_abbrev=False)
    compile_task.add_common_arguments(ddl)
    ddl.add_argument("--dialect", required=True, metavar="TYPE", choices=list(adapter_types),
                     help="SQL dialect of the files, as an adapter type")
    ddl.add_argument("--out", required=True, metavar="DIR", help=_HELP_OUT_IMPORT)
    ddl.add_argument("--default-schema", default="public", metavar="S",
                     help="Schema for tables that name none (default: public)")
    ddl.add_argument("--overwrite", action="store_true", help=_HELP_OVERWRITE)
    ddl.add_argument("files", nargs="+", metavar="FILE", help="DDL file to import (one or more)")
    ddl.set_defaults(func=_import_ddl)

    dbt = verbs.add_parser("dbt", allow_abbrev=False)
    dbt_sub = dbt.add_subparsers(dest="subcommand", required=True)

    exp = dbt_sub.add_parser("export", allow_abbrev=False)
    compile_task.add_common_arguments(exp)
    exp.add_argument("--out", required=True, metavar="DIR", help="Directory for the dbt YAML files")
    exp.add_argument("--contracts", action="store_true",
                     help="Also write model contracts with enforced column types and constraints")
    exp.add_argument("--no-dbt-utils", action="store_true",
                     help="Use only dbt's builtin tests, never dbt_utils tests")
    exp.add_argument("--overwrite", action="store_true", help=_HELP_OVERWRITE)
    exp.add_argument("--check", action="store_true",
                     help="Write nothing; exit 1 with a diff when any file under DIR differs from what dmt would write")
    exp.set_defaults(func=_dbt_export)

    lin = dbt_sub.add_parser("lineage", allow_abbrev=False)
    compile_task.add_common_arguments(lin)
    lin.add_argument("--dbt-manifest", required=True, metavar="FILE",
                     help="The dbt manifest.json to read")
    lin.set_defaults(func=_dbt_lineage)

    return parser


def _relation_key(node):
    parts = [_get(node, "database"), _get(node, "schema"), _get(node, "name")]
    return ".".join(p for p in parts if p).lower()


def _convert_and_write(catalog, dialect, fold_case, keep_names, out_dir, overwrite, repo_root):
    rev = _load("reverse-engineer", "reverse_engineer", repo_root)
    caps = _get(dialect, "capabilities")
    if keep_names:
        keep_names = bool(_get(caps, "constraint_names"))
    defaults = _get(caps, "defaults")
    modes = _get(caps, "modes")
    fk_enforcement = None
    if defaults["foreign_key"] != "native" and "native" in modes["foreign_key"]:
        fk_enforcement = "native"
    files = rev.to_model_files(catalog, fold_case=fold_case, keep_constraint_names=keep_names,
                               foreign_key_enforcement=fk_enforcement)
    written = rev.write_model_files(files, out_dir, overwrite=overwrite)
    for path in written:
        print(path)
    print("Imported %d table(s)" % len(files))
    return 0


def _import_warehouse(args, repo_root):
    compile_task = _load("compile-task", "compile_task", repo_root)
    connectors = _load("connectors", "connectors", repo_root)
    introspector = _load("catalog-introspector", "catalog_introspector", repo_root)
    ctx = compile_task.build_context(args, repo_root=repo_root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    with connectors.connect(target, repo_root=repo_root) as conn:
        catalog = introspector.introspect(conn, dialect, list(args.schema),
                                          database=_get(target, "database"), repo_root=repo_root)
    fold_case = args.fold_case
    if fold_case is None:
        fold_case = "lower" if _get(target, "type") in ("snowflake", "oracle") else "preserve"
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    return _convert_and_write(catalog, dialect, fold_case, not args.no_constraint_names,
                              out_dir, args.overwrite, repo_root)


def _import_ddl(args, repo_root):
    compile_task = _load("compile-task", "compile_task", repo_root)
    ddl_importer = _load("ddl-importer", "ddl_importer", repo_root)
    registry = _load("dialect-registry", "dialect_registry", repo_root)
    ctx = compile_task.build_context(args, needs_target=False, repo_root=repo_root)
    dialect = registry.get_dialect(args.dialect, repo_root=repo_root)
    catalogs = []
    merged = {}
    warnings = []
    for path in args.files:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        result = ddl_importer.import_ddl(text, args.dialect, default_schema=args.default_schema,
                                         repo_root=repo_root)
        catalog = _get(result, "catalog")
        catalogs.append(catalog)
        warnings.extend(_get(result, "warnings") or [])
        for uid, node in (_get(catalog, "nodes") or {}).items():
            key = _relation_key(node)
            if key in merged:
                del merged[key]
                warnings.append("table %s is defined again in %s; the later definition replaces the earlier one"
                                % (key, path))
            merged[key] = (uid, node)
    for text in warnings:
        print("warning: %s" % text, file=sys.stderr)
    nodes = {uid: node for uid, node in merged.values()}
    base = catalogs[0]
    if isinstance(base, dict):
        catalog = dict(base, nodes=nodes)
    else:
        catalog = copy.copy(base)
        catalog.nodes = nodes
    fold_case = "lower" if args.dialect in ("snowflake", "oracle") else "preserve"
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    return _convert_and_write(catalog, dialect, fold_case, True, out_dir, args.overwrite, repo_root)


def _compile(args, repo_root):
    compile_task = _load("compile-task", "compile_task", repo_root)
    ctx = compile_task.build_context(args, repo_root=repo_root)
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    compile_task.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
    return ctx, outcome


def _dbt_export(args, repo_root):
    exporter = _load("dbt-exporter", "dbt_exporter", repo_root)
    ctx, outcome = _compile(args, repo_root)
    if not _get(outcome, "ok"):
        return 1
    files = exporter.export(_get(outcome, "manifest"), _get(ctx, "dialect"),
                            contracts=args.contracts, dbt_utils=not args.no_dbt_utils,
                            repo_root=repo_root)
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    targets = [(os.path.join(out_dir, rel), text) for rel, text in files.items()]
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
                                            fromfile=path, tofile=path + " (expected)")
                sys.stdout.write("".join(diff))
                print("%s is out of date" % path, file=sys.stderr)
        if differs:
            print("run dmt dbt export --overwrite to regenerate", file=sys.stderr)
            return 1
        print("dbt files are up to date")
        return 0
    existing = [path for path, _ in targets if os.path.exists(path)]
    if existing and not args.overwrite:
        for path in existing:
            print("error: %s already exists; use --overwrite to replace it" % path, file=sys.stderr)
        return 1
    for path, text in targets:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        print(path)
    return 0


def _dbt_lineage(args, repo_root):
    importer = _load("dbt-importer", "dbt_importer", repo_root)
    ctx, outcome = _compile(args, repo_root)
    if not _get(outcome, "ok"):
        return 1
    nodes = _get(_get(outcome, "manifest"), "nodes") or {}
    entities = {uid: node for uid, node in nodes.items() if uid.startswith("entity.")}
    keys = {uid: _relation_key(node) for uid, node in entities.items()}
    lineage = importer.read_dbt_manifest(args.dbt_manifest)
    links = importer.link(lineage, sorted(set(keys.values())))
    for uid in sorted(entities):
        entry = links.get(keys[uid]) or {}
        sources = _get(entry, "sources") or []
        models = _get(entry, "models") or []
        if sources:
            print("%s: %d source(s), %d model(s)" % (_get(entities[uid], "name"), len(sources), len(models)))
            for model_id in models:
                print("  %s" % model_id)
    return 0


def main(argv, *, repo_root=None):
    try:
        compile_task = _load("compile-task", "compile_task", repo_root)
        registry = _load("dialect-registry", "dialect_registry", repo_root)
        parser = _build_parser(compile_task, registry.adapter_types())
        try:
            args = parser.parse_args(list(argv))
        except _UsageError:
            return 3
        except _HelpShown:
            return 0
        return args.func(args, repo_root)
    except Exception as exc:
        print("error: %s" % exc, file=sys.stderr)
        if any(cls.__name__ == "ConnectionFailed" for cls in type(exc).__mro__):
            return 4
        return 1
