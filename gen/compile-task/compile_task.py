"""dmt verbs that work on the model alone, and the shared task setup."""

import argparse
import dataclasses
import importlib.util
import json
import os
import shutil
import sys

import yaml


HELP_PROJECT_DIR = "Directory holding dmt_project.yml (default: the current directory)"
HELP_PROFILES_DIR = (
    "Directory holding profiles.yml (default: DMT_PROFILES_DIR, the project "
    "directory, ~/.dmt, then ~/.dbt)"
)
HELP_TARGET = "Target of the profile to use (default: DMT_TARGET, then the profile's target)"
HELP_VARS = "Project variables as a YAML mapping, e.g. '{region: eu}'"
HELP_LOG_FORMAT = "Log output format: text or json"
HELP_LOG_LEVEL = "Lowest log level shown: debug, info, warn or error (default: info)"
HELP_SELECT = "Include the nodes these selectors match (repeatable)"
HELP_EXCLUDE = "Leave out the nodes these selectors match (repeatable)"
HELP_STATE = "Directory holding a previous manifest.json, compared by state: selectors"
HELP_OUTPUT = "Output format: name (default), id, path or json"
HELP_UPGRADE = "Ignore package-lock.yml and resolve every package again"


# ---------------------------------------------------------------------------
# Dependency loading


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, name, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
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


# ---------------------------------------------------------------------------
# Data types


@dataclasses.dataclass
class Context:
    project: object = None
    target: object = None
    dialect: object = None
    project_dir: str = None
    target_dir: str = None


@dataclasses.dataclass
class CompileOutcome:
    manifest: object = None
    diagnostics: list = dataclasses.field(default_factory=list)
    ok: bool = False


# ---------------------------------------------------------------------------
# Argument parsing


class _ParseExit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _ParseExit(status)

    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise _ParseExit(3)


def _parse_vars(text):
    try:
        value = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise argparse.ArgumentTypeError("invalid YAML: %s" % exc)
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError("must be a YAML mapping")
    return value


def add_common_arguments(parser):
    parser.add_argument("--project-dir", metavar="DIR", default=".", help=HELP_PROJECT_DIR)
    parser.add_argument("--profiles-dir", metavar="DIR", default=None, help=HELP_PROFILES_DIR)
    parser.add_argument("--target", metavar="NAME", default=None, help=HELP_TARGET)
    parser.add_argument("--vars", metavar="YAML", type=_parse_vars, default=None, help=HELP_VARS)
    parser.add_argument("--log-format", choices=["text", "json"], default=None, help=HELP_LOG_FORMAT)
    parser.add_argument(
        "--log-level",
        metavar="LEVEL",
        choices=["debug", "info", "warn", "error"],
        default="info",
        help=HELP_LOG_LEVEL,
    )


def _add_selection(parser):
    parser.add_argument("-s", "--select", dest="select", nargs="+", action="append",
                        metavar="S", default=None, help=HELP_SELECT)
    parser.add_argument("--exclude", dest="exclude", nargs="+", action="append",
                        metavar="S", default=None, help=HELP_EXCLUDE)


def _build_parser():
    parser = _Parser(prog="dmt", allow_abbrev=False)
    sub = parser.add_subparsers(dest="verb", required=True)

    p = sub.add_parser("parse", allow_abbrev=False)
    add_common_arguments(p)

    p = sub.add_parser("compile", allow_abbrev=False)
    add_common_arguments(p)
    _add_selection(p)
    p.add_argument("--state", metavar="DIR", default=None, help=HELP_STATE)

    p = sub.add_parser("ls", allow_abbrev=False)
    add_common_arguments(p)
    _add_selection(p)
    p.add_argument("--state", metavar="DIR", default=None, help=HELP_STATE)
    p.add_argument("--output", choices=["name", "id", "path", "json"], default="name",
                   help=HELP_OUTPUT)

    p = sub.add_parser("lint", allow_abbrev=False)
    add_common_arguments(p)
    _add_selection(p)

    p = sub.add_parser("deps", allow_abbrev=False)
    add_common_arguments(p)
    p.add_argument("--upgrade", action="store_true", help=HELP_UPGRADE)

    p = sub.add_parser("clean", allow_abbrev=False)
    add_common_arguments(p)

    sub.add_parser("schema", allow_abbrev=False)
    return parser


def _flat(groups):
    if not groups:
        return None
    return [s for group in groups for s in group]


# ---------------------------------------------------------------------------
# Shared setup


def build_context(args, *, needs_target=True, repo_root=None):
    pc = _load("project-config", "project_config", repo_root)
    dmt_logging = _load("dmt-logging", "dmt_logging", repo_root)
    project = pc.load_project(args.project_dir, cli_vars=args.vars)
    project_dir = os.path.abspath(_get(project, "project_dir"))
    target_dir = os.path.abspath(os.path.join(project_dir, _get(project, "target_path")))
    dmt_logging.configure(
        fmt=args.log_format or os.environ.get("DMT_LOG_FORMAT"),
        level=args.log_level,
        stream=sys.stderr,
        log_path=os.path.join(target_dir, "dmt.log"),
    )
    target = None
    dialect = None
    if needs_target:
        target = pc.load_target(project, profiles_dir=args.profiles_dir, target=args.target,
                                repo_root=repo_root)
        registry = _load("dialect-registry", "dialect_registry", repo_root)
        dialect = registry.get_dialect(
            _get(target, "type"),
            quoting=_get(project, "quoting")["identifier"],
            repo_root=repo_root,
        )
        defaults = _get(project, "defaults")
        for key in ("schema", "audit_schema"):
            if defaults[key] is None:
                defaults[key] = _get(target, "schema")
    return Context(project=project, target=target, dialect=dialect,
                   project_dir=project_dir, target_dir=target_dir)


def _name_diagnostics(entities, dialect, Diagnostic):
    limit = _get(_get(dialect, "capabilities"), "max_identifier_length")
    dialect_name = _get(dialect, "name")
    out = []

    def clash(a, b):
        return a.lower() != b.lower() and a[:limit].lower() == b[:limit].lower()

    def report(node, a, b):
        out.append(Diagnostic(
            severity="error",
            code="E303",
            message="names %s and %s are the same in the first %s characters, which is all %s keeps"
            % (a, b, limit, dialect_name),
            path=_get(node, "original_file_path"),
            line=None,
            node=_get(node, "unique_id"),
        ))

    seen = []
    for node in entities:
        pk = _get(node, "primary_key")
        keyed = [_get(pk, "name")] if pk is not None else []
        keyed += [_get(k, "name") for k in _get(node, "unique_keys")]
        fks = [_get(k, "name") for k in _get(node, "foreign_keys")]
        checks = [_get(k, "name") for k in _get(node, "checks")]
        checks += [_get(k, "name") for k in dialect.accepted_value_checks(node)]
        index_names = [_get(k, "name") for k in _get(node, "indexes")]
        names = keyed + fks + checks + index_names
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                if clash(a, b):
                    report(node, a, b)
        schema_names = keyed + index_names
        schema = str(_get(node, "schema")).lower()
        for prev_schema, prev_names in seen:
            if prev_schema == schema:
                for a in prev_names:
                    for b in schema_names:
                        if clash(a, b):
                            report(node, a, b)
        seen.append((schema, schema_names))
    return out


def compile_context(ctx, *, repo_root=None):
    mc = _load("model-compiler", "model_compiler", repo_root)
    dc = _load("dialect-core", "dialect_core", repo_root)
    result = mc.compile_project(ctx.project, ctx.target, repo_root=repo_root)
    diagnostics = list(_get(result, "diagnostics"))
    manifest = _get(result, "manifest")
    if manifest is not None:
        adapter = _get(ctx.target, "type")
        strict = _get(ctx.project, "defaults")["strict_constraints"]
        capabilities = _get(ctx.dialect, "capabilities")
        entities = [n for n in _get(manifest, "nodes").values()
                    if _get(n, "resource_type") == "entity"]
        for node in entities:
            path = _get(node, "original_file_path")
            uid = _get(node, "unique_id")
            options = _get(node, "physical").get(adapter, {})
            for msg in ctx.dialect.validate_physical(options):
                diagnostics.append(mc.Diagnostic(
                    severity="error", code="E301",
                    message="physical.%s: %s" % (adapter, msg),
                    path=path, line=None, node=uid,
                ))
            resolved = dc.resolve_enforcement(node, capabilities, strict=strict)
            for msg in _get(resolved, "errors"):
                diagnostics.append(mc.Diagnostic(
                    severity="error", code="E302", message=msg,
                    path=path, line=None, node=uid,
                ))
        diagnostics.extend(_name_diagnostics(entities, ctx.dialect, mc.Diagnostic))
    ok = not any(_get(d, "severity") == "error" for d in diagnostics)
    return CompileOutcome(manifest=manifest if ok else None, diagnostics=diagnostics, ok=ok)


def print_diagnostics(diagnostics, stream):
    errors = [d for d in diagnostics if _get(d, "severity") == "error"]
    warnings = [d for d in diagnostics if _get(d, "severity") != "error"]
    for d in errors + warnings:
        stream.write(str(d) + "\n")
    stream.write("%d error(s), %d warning(s)\n" % (len(errors), len(warnings)))


# ---------------------------------------------------------------------------
# Verbs


def _cmd_parse(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    mfl = _load("model-file-loader", "model_file_loader", repo_root)
    ms = _load("model-schema", "model_schema", repo_root)
    failed = False
    try:
        docs = mfl.load_all(ctx.project, repo_root=repo_root)
    except mfl.LoadError as exc:
        print(str(exc))
        failed = True
        docs = []
    for doc in docs:
        rel_path = _get(_get(doc, "ref"), "rel_path")
        for issue in ms.validate(_get(doc, "data")):
            failed = True
            line = mfl.line_of(doc, _get(issue, "pointer"))
            print("%s:%s: error E102: %s" % (rel_path, line, _get(issue, "message")))
    print("Parsed %d model file(s)" % len(docs))
    return 1 if failed else 0


def _plural(count, singular, plural):
    return "%d %s" % (count, singular if count == 1 else plural)


def _cmd_compile(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    print_diagnostics(outcome.diagnostics, sys.stdout)
    if not outcome.ok:
        return 1
    mt = _load("manifest-types", "manifest_types", repo_root)
    os.makedirs(ctx.target_dir, exist_ok=True)
    mt.write_manifest(outcome.manifest, os.path.join(ctx.target_dir, "manifest.json"))
    nodes = list(_get(outcome.manifest, "nodes").values())
    entities = sum(1 for n in nodes if _get(n, "resource_type") == "entity")
    sources = sum(1 for n in nodes if _get(n, "resource_type") == "source")
    relationships = sum(len(_get(n, "foreign_keys")) for n in nodes)
    print("Compiled %s, %s, %s" % (
        _plural(entities, "entity", "entities"),
        _plural(sources, "source", "sources"),
        _plural(relationships, "relationship", "relationships"),
    ))
    return 0


def _cmd_ls(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    if not outcome.ok:
        print_diagnostics(outcome.diagnostics, sys.stderr)
        return 1
    manifest = outcome.manifest
    previous = None
    if args.state:
        sc = _load("state-compare", "state_compare", repo_root)
        previous = sc.load_state(args.state, repo_root=repo_root)
    se = _load("selector-engine", "selector_engine", repo_root)
    selected = se.select(manifest, _flat(args.select), _flat(args.exclude),
                         previous=previous, repo_root=repo_root)
    nodes = _get(manifest, "nodes")
    if args.output == "json":
        rows = []
        for uid in selected:
            n = nodes[uid]
            rows.append({
                "unique_id": _get(n, "unique_id"),
                "name": _get(n, "name"),
                "schema": _get(n, "schema"),
                "resource_type": _get(n, "resource_type"),
                "path": _get(n, "original_file_path"),
            })
        print(json.dumps(rows, indent=2))
        return 0
    field = {"name": "name", "id": "unique_id", "path": "original_file_path"}[args.output]
    for uid in selected:
        print(_get(nodes[uid], field))
    return 0


def _cmd_lint(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    if not outcome.ok:
        print_diagnostics(outcome.diagnostics, sys.stderr)
        return 1
    manifest = outcome.manifest
    se = _load("selector-engine", "selector_engine", repo_root)
    selected = set(se.select(manifest, _flat(args.select), _flat(args.exclude),
                             repo_root=repo_root))
    cf = _load("constraint-fixtures", "constraint_fixtures", repo_root)
    linter = _load("model-linter", "model_linter", repo_root)
    try:
        fixtures = cf.load_fixtures(ctx.project_dir, _get(ctx.project, "fixture_paths"), manifest)
    except cf.FixtureError as exc:
        for message in _get(exc, "messages"):
            print(message, file=sys.stderr)
        return 3
    try:
        findings = linter.lint(manifest, _get(ctx.project, "lint"), fixtures)
    except linter.LintConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    errors = 0
    warnings = 0
    for f in findings:
        uid = _get(f, "node")
        if uid not in selected:
            continue
        severity = _get(f, "severity")
        column = _get(f, "column")
        where = uid if column is None else "%s.%s" % (uid, column)
        print("%s %s %s: %s" % (severity, _get(f, "rule"), where, _get(f, "message")))
        if severity == "error":
            errors += 1
        else:
            warnings += 1
    print("%d error(s), %d warning(s)" % (errors, warnings))
    return 1 if errors else 0


def _cmd_deps(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    pm = _load("package-manager", "package_manager", repo_root)
    try:
        installed = pm.install(ctx.project, upgrade=args.upgrade, repo_root=repo_root)
    except pm.PackageError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if not installed:
        print("No packages to install")
    for pkg in installed:
        commit = _get(pkg, "commit")
        extra = "" if commit is None else " %s" % commit
        print("Installed %s (%s%s)" % (_get(pkg, "name"), _get(pkg, "kind"), extra))
    return 0


def _cmd_clean(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    packages_dir = os.path.abspath(
        os.path.join(ctx.project_dir, _get(ctx.project, "packages_install_path")))
    for path in (ctx.target_dir, packages_dir):
        if os.path.isdir(path):
            shutil.rmtree(path)
            print("Removed %s" % path)
    return 0


def _cmd_schema(args, repo_root):
    ms = _load("model-schema", "model_schema", repo_root)
    print(json.dumps(ms.json_schema(), indent=2))
    return 0


_VERBS = {
    "parse": _cmd_parse,
    "compile": _cmd_compile,
    "ls": _cmd_ls,
    "lint": _cmd_lint,
    "deps": _cmd_deps,
    "clean": _cmd_clean,
    "schema": _cmd_schema,
}


def main(argv, *, repo_root=None):
    parser = _build_parser()
    try:
        args = parser.parse_args(list(argv))
    except _ParseExit as exc:
        return exc.status
    pc = _load("project-config", "project_config", repo_root)
    se = _load("selector-engine", "selector_engine", repo_root)
    try:
        return _VERBS[args.verb](args, repo_root)
    except pc.ConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    except se.SelectorError as exc:
        print(str(exc), file=sys.stderr)
        return 3
