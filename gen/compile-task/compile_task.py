"""dmt verbs that work on the model alone, plus shared setup for other tasks."""

import argparse
import importlib.util
import json
import os
import shutil
import sys
from dataclasses import dataclass, field
from typing import Any, List

import yaml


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
            return d
        d = parent


def _load(slug, name, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else ""
    if not base or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, name, "__init__.py")
    if os.path.isfile(pkg_init):
        path = pkg_init
        locations = [os.path.join(base, name)]
    else:
        path = os.path.join(base, name + ".py")
        locations = None
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=locations)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass
class Context:
    project: Any = None
    target: Any = None
    dialect: Any = None
    project_dir: str = None
    target_dir: str = None


@dataclass
class CompileOutcome:
    manifest: Any = None
    diagnostics: List[Any] = field(default_factory=list)
    ok: bool = False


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
        raise _ParserExit(status)


def _parse_vars(text):
    try:
        value = yaml.safe_load(text)
    except yaml.YAMLError:
        value = None
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError("--vars must be a YAML mapping")
    return value


def add_common_arguments(parser):
    parser.add_argument(
        "--project-dir", metavar="DIR", default=".",
        help="Directory holding dmt_project.yml (default: the current directory)")
    parser.add_argument(
        "--profiles-dir", metavar="DIR", default=None,
        help="Directory holding profiles.yml (default: DMT_PROFILES_DIR, "
             "the project directory, ~/.dmt, then ~/.dbt)")
    parser.add_argument(
        "--target", metavar="NAME", default=None,
        help="Target of the profile to use (default: DMT_TARGET, then the profile's target)")
    parser.add_argument(
        "--vars", metavar="YAML", type=_parse_vars, default=None,
        help="Project variables as a YAML mapping, e.g. '{region: eu}'")
    parser.add_argument(
        "--log-format", choices=["text", "json"], default=None,
        help="Log output format: text or json")
    parser.add_argument(
        "--log-level", metavar="LEVEL", choices=["debug", "info", "warn", "error"],
        default="info",
        help="Lowest log level shown: debug, info, warn or error (default: info)")


def _add_selection(parser):
    parser.add_argument(
        "--select", "-s", metavar="S", nargs="+", action="extend", default=None,
        help="Include the nodes these selectors match (repeatable)")
    parser.add_argument(
        "--exclude", metavar="S", nargs="+", action="extend", default=None,
        help="Leave out the nodes these selectors match (repeatable)")


def _add_state(parser):
    parser.add_argument(
        "--state", metavar="DIR", default=None,
        help="Directory holding a previous manifest.json, compared by state: selectors")


def _build_parser():
    parser = _Parser(prog="dmt", allow_abbrev=False)
    sub = parser.add_subparsers(dest="verb", required=True, metavar="VERB")

    p = sub.add_parser("parse", allow_abbrev=False)
    add_common_arguments(p)

    p = sub.add_parser("compile", allow_abbrev=False)
    add_common_arguments(p)
    _add_selection(p)
    _add_state(p)

    p = sub.add_parser("ls", allow_abbrev=False)
    add_common_arguments(p)
    _add_selection(p)
    _add_state(p)
    p.add_argument(
        "--output", choices=["name", "id", "path", "json"], default="name",
        help="Output format: name (default), id, path or json")

    p = sub.add_parser("lint", allow_abbrev=False)
    add_common_arguments(p)
    _add_selection(p)

    p = sub.add_parser("deps", allow_abbrev=False)
    add_common_arguments(p)
    p.add_argument(
        "--upgrade", action="store_true",
        help="Ignore package-lock.yml and resolve every package again")

    p = sub.add_parser("clean", allow_abbrev=False)
    add_common_arguments(p)

    sub.add_parser("schema", allow_abbrev=False)
    return parser


# ---------------------------------------------------------------------------
# Shared setup
# ---------------------------------------------------------------------------

def build_context(args, *, needs_target=True, repo_root=None):
    pc = _load("project-config", "project_config", repo_root)
    logging_mod = _load("dmt-logging", "dmt_logging", repo_root)

    project = pc.load_project(args.project_dir, cli_vars=args.vars)
    project_dir = os.path.abspath(_get(project, "project_dir"))
    target_dir = os.path.abspath(os.path.join(project_dir, _get(project, "target_path")))

    fmt = args.log_format or os.environ.get("DMT_LOG_FORMAT")
    logging_mod.configure(fmt=fmt, level=args.log_level, stream=sys.stderr,
                          log_path=os.path.join(target_dir, "dmt.log"))

    target = None
    dialect = None
    if needs_target:
        target = pc.load_target(project, profiles_dir=args.profiles_dir,
                                target=args.target, repo_root=repo_root)
        registry = _load("dialect-registry", "dialect_registry", repo_root)
        quoting = _get(_get(project, "quoting"), "identifier")
        dialect = registry.get_dialect(_get(target, "type"), quoting=quoting,
                                       repo_root=repo_root)
        defaults = _get(project, "defaults")
        target_schema = _get(target, "schema")
        for key in ("schema", "audit_schema"):
            if defaults.get(key) is None:
                defaults[key] = target_schema

    return Context(project=project, target=target, dialect=dialect,
                   project_dir=project_dir, target_dir=target_dir)


def compile_context(ctx, *, repo_root=None):
    mc = _load("model-compiler", "model_compiler", repo_root)
    core = _load("dialect-core", "dialect_core", repo_root)

    result = mc.compile_project(ctx.project, ctx.target, repo_root=repo_root)
    diagnostics = list(_get(result, "diagnostics") or [])
    manifest = _get(result, "manifest")

    if manifest is not None:
        adapter = _get(ctx.target, "type")
        strict = _get(ctx.project, "defaults")["strict_constraints"]
        capabilities = _get(ctx.dialect, "capabilities")
        for uid, node in _get(manifest, "nodes").items():
            if _get(node, "resource_type") != "entity":
                continue
            path = _get(node, "original_file_path")
            options = _get(_get(node, "physical"), adapter) or {}
            for message in ctx.dialect.validate_physical(options):
                diagnostics.append(mc.Diagnostic(
                    severity="error", code="E301",
                    message="physical.%s: %s" % (adapter, message),
                    path=path, line=None, node=uid))
            resolved = core.resolve_enforcement(node, capabilities, strict=strict)
            for message in _get(resolved, "errors"):
                diagnostics.append(mc.Diagnostic(
                    severity="error", code="E302", message=message,
                    path=path, line=None, node=uid))

    ok = not any(_get(d, "severity") == "error" for d in diagnostics)
    return CompileOutcome(manifest=manifest if ok else None,
                          diagnostics=diagnostics, ok=ok)


def print_diagnostics(diagnostics, stream):
    errors = [d for d in diagnostics if _get(d, "severity") == "error"]
    warnings = [d for d in diagnostics if _get(d, "severity") == "warning"]
    for d in errors + warnings:
        stream.write(str(d) + "\n")
    stream.write("%d error(s), %d warning(s)\n" % (len(errors), len(warnings)))


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _cmd_parse(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    loader = _load("model-file-loader", "model_file_loader", repo_root)
    schema = _load("model-schema", "model_schema", repo_root)
    try:
        docs = loader.load_all(ctx.project, repo_root=repo_root)
    except loader.LoadError as err:
        print(str(err))
        print("Parsed 0 model file(s)")
        return 1
    failed = False
    for doc in docs:
        rel_path = _get(_get(doc, "ref"), "rel_path")
        for issue in schema.validate(_get(doc, "data")):
            failed = True
            pointer = _get(issue, "pointer")
            line = loader.line_of(doc, pointer)
            print("%s:%s: error E102: %s" % (rel_path, line, _get(issue, "message")))
    print("Parsed %d model file(s)" % len(docs))
    return 1 if failed else 0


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
    relationships = sum(len(_get(n, "foreign_keys") or []) for n in nodes)
    print("Compiled %d entities, %d sources, %d relationships"
          % (entities, sources, relationships))
    return 0


def _cmd_ls(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    if not outcome.ok:
        print_diagnostics(outcome.diagnostics, sys.stdout)
        return 1
    se = _load("selector-engine", "selector_engine", repo_root)
    previous = None
    if args.state:
        sc = _load("state-compare", "state_compare", repo_root)
        previous = sc.load_state(args.state, repo_root=repo_root)
    try:
        ids = se.select(outcome.manifest, args.select, args.exclude,
                        previous=previous, repo_root=repo_root)
    except se.SelectorError as err:
        sys.stderr.write(str(err) + "\n")
        return 3
    nodes = _get(outcome.manifest, "nodes")
    if args.output == "json":
        rows = []
        for uid in ids:
            node = nodes[uid]
            rows.append({
                "unique_id": uid,
                "name": _get(node, "name"),
                "schema": _get(node, "schema"),
                "resource_type": _get(node, "resource_type"),
                "path": _get(node, "original_file_path"),
            })
        print(json.dumps(rows, indent=2))
        return 0
    field_name = {"name": "name", "id": "unique_id",
                  "path": "original_file_path"}[args.output]
    for uid in ids:
        print(_get(nodes[uid], field_name))
    return 0


def _cmd_lint(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    if not outcome.ok:
        print_diagnostics(outcome.diagnostics, sys.stdout)
        return 1
    se = _load("selector-engine", "selector_engine", repo_root)
    ml = _load("model-linter", "model_linter", repo_root)
    try:
        ids = set(se.select(outcome.manifest, args.select, args.exclude,
                            repo_root=repo_root))
    except se.SelectorError as err:
        sys.stderr.write(str(err) + "\n")
        return 3
    try:
        findings = ml.lint(outcome.manifest, _get(ctx.project, "lint"))
    except ml.LintConfigError as err:
        sys.stderr.write(str(err) + "\n")
        return 3
    errors = 0
    warnings = 0
    for finding in findings:
        node = _get(finding, "node")
        if node not in ids:
            continue
        severity = _get(finding, "severity")
        column = _get(finding, "column")
        location = node if column is None else "%s.%s" % (node, column)
        print("%s %s %s: %s" % (severity, _get(finding, "rule"), location,
                                _get(finding, "message")))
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
        packages = pm.install(ctx.project, upgrade=args.upgrade, repo_root=repo_root)
    except pm.PackageError as err:
        sys.stderr.write(str(err) + "\n")
        return 1
    if not packages:
        print("No packages to install")
    for pkg in packages:
        commit = _get(pkg, "commit")
        suffix = " %s" % commit if commit else ""
        print("Installed %s (%s%s)" % (_get(pkg, "name"), _get(pkg, "kind"), suffix))
    return 0


def _cmd_clean(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    packages_dir = os.path.abspath(os.path.join(
        ctx.project_dir, _get(ctx.project, "packages_install_path")))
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
}


def main(argv, *, repo_root=None):
    parser = _build_parser()
    try:
        args = parser.parse_args(list(argv))
    except _ParserExit as exc:
        return exc.status
    if args.verb == "schema":
        return _cmd_schema(args, repo_root)
    pc = _load("project-config", "project_config", repo_root)
    try:
        return _VERBS[args.verb](args, repo_root)
    except pc.ConfigError as err:
        sys.stderr.write(str(err) + "\n")
        return 3
