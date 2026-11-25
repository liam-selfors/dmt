"""dmt verbs that work on the model alone, plus the shared task setup."""

import argparse
import importlib.util
import json
import os
import shutil
import sys
from dataclasses import dataclass
from typing import Any

import yaml


# --------------------------------------------------------------------------
# Dependency loading
# --------------------------------------------------------------------------

def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _load(slug, modname, repo_root):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, modname, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


# --------------------------------------------------------------------------
# Data types
# --------------------------------------------------------------------------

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
    diagnostics: list = None
    ok: bool = False


# --------------------------------------------------------------------------
# Argument parsing
# --------------------------------------------------------------------------

def _parse_vars(text):
    try:
        value = yaml.safe_load(text)
    except yaml.YAMLError:
        value = None
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError("--vars must be a YAML mapping")
    return value


def add_common_arguments(parser):
    parser.add_argument("--project-dir", default=".")
    parser.add_argument("--profiles-dir", default=None)
    parser.add_argument("--target", default=None)
    parser.add_argument("--vars", type=_parse_vars, default=None)
    parser.add_argument("--log-format", choices=["text", "json"], default=None)
    parser.add_argument("--log-level", choices=["debug", "info", "warn", "error"],
                        default="info")


def _add_selection(parser):
    parser.add_argument("-s", "--select", nargs="+", action="append", default=None)
    parser.add_argument("--exclude", nargs="+", action="append", default=None)


def _build_parser():
    parser = argparse.ArgumentParser(prog="dmt")
    sub = parser.add_subparsers(dest="verb", required=True)

    p = sub.add_parser("parse")
    add_common_arguments(p)

    p = sub.add_parser("compile")
    add_common_arguments(p)
    _add_selection(p)
    p.add_argument("--state", default=None)

    p = sub.add_parser("ls")
    add_common_arguments(p)
    _add_selection(p)
    p.add_argument("--state", default=None)
    p.add_argument("--output", choices=["name", "id", "path", "json"], default="name")

    p = sub.add_parser("lint")
    add_common_arguments(p)
    _add_selection(p)

    p = sub.add_parser("deps")
    add_common_arguments(p)
    p.add_argument("--upgrade", action="store_true")

    p = sub.add_parser("clean")
    add_common_arguments(p)

    sub.add_parser("schema")
    return parser


def _flatten(groups):
    if groups is None:
        return None
    return [value for group in groups for value in group]


# --------------------------------------------------------------------------
# Shared setup
# --------------------------------------------------------------------------

def build_context(args, *, needs_target=True, repo_root=None):
    dmt_logging = _load("dmt-logging", "dmt_logging", repo_root)
    project_config = _load("project-config", "project_config", repo_root)

    project = project_config.load_project(
        os.path.abspath(args.project_dir), cli_vars=args.vars)
    project_dir = _get(project, "project_dir")
    target_dir = os.path.join(project_dir, _get(project, "target_path"))
    os.makedirs(target_dir, exist_ok=True)

    dmt_logging.configure(
        fmt=args.log_format or os.environ.get("DMT_LOG_FORMAT"),
        level=args.log_level,
        stream=sys.stderr,
        log_path=os.path.join(target_dir, "dmt.log"),
    )

    target = None
    dialect = None
    if needs_target:
        target = project_config.load_target(
            project, profiles_dir=args.profiles_dir, target=args.target,
            repo_root=repo_root)
        registry = _load("dialect-registry", "dialect_registry", repo_root)
        dialect = registry.get_dialect(
            _get(target, "type"),
            quoting=_get(project, "quoting")["identifier"],
            repo_root=repo_root)
        defaults = _get(project, "defaults")
        target_schema = _get(target, "schema")
        if defaults.get("schema") is None:
            defaults["schema"] = target_schema
        if defaults.get("audit_schema") is None:
            defaults["audit_schema"] = target_schema

    return Context(project=project, target=target, dialect=dialect,
                   project_dir=project_dir, target_dir=target_dir)


def compile_context(ctx, *, repo_root=None):
    model_compiler = _load("model-compiler", "model_compiler", repo_root)
    dialect_core = _load("dialect-core", "dialect_core", repo_root)

    result = model_compiler.compile_project(ctx.project, ctx.target, repo_root=repo_root)
    manifest = _get(result, "manifest")
    diagnostics = list(_get(result, "diagnostics"))

    if manifest is not None:
        strict = _get(ctx.project, "defaults")["strict_constraints"]
        adapter = _get(ctx.target, "type")
        capabilities = _get(ctx.dialect, "capabilities")
        for uid, node in _get(manifest, "nodes").items():
            if _get(node, "resource_type") != "entity":
                continue
            path = _get(node, "original_file_path")
            options = _get(node, "physical").get(adapter, {})
            for message in ctx.dialect.validate_physical(options):
                diagnostics.append(model_compiler.Diagnostic(
                    severity="error", code="E301",
                    message="physical.%s: %s" % (adapter, message),
                    path=path, line=None, node=uid))
            resolved = dialect_core.resolve_enforcement(node, capabilities, strict=strict)
            for message in _get(resolved, "errors"):
                diagnostics.append(model_compiler.Diagnostic(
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


# --------------------------------------------------------------------------
# Verbs
# --------------------------------------------------------------------------

def _cmd_parse(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    loader = _load("model-file-loader", "model_file_loader", repo_root)
    model_schema = _load("model-schema", "model_schema", repo_root)
    try:
        docs = loader.load_all(ctx.project, repo_root=repo_root)
    except loader.LoadError as exc:
        print(str(exc))
        return 1
    failed = False
    for doc in docs:
        rel_path = _get(_get(doc, "ref"), "rel_path")
        for issue in model_schema.validate(_get(doc, "data")):
            failed = True
            line = loader.line_of(doc, _get(issue, "pointer"))
            print("%s:%s: error E102: %s" % (rel_path, line, _get(issue, "message")))
    print("Parsed %d model file(s)" % len(docs))
    return 1 if failed else 0


def _cmd_compile(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    print_diagnostics(outcome.diagnostics, sys.stdout)
    if not outcome.ok:
        return 1
    manifest_types = _load("manifest-types", "manifest_types", repo_root)
    manifest = outcome.manifest
    manifest_types.write_manifest(manifest, os.path.join(ctx.target_dir, "manifest.json"))
    nodes = list(_get(manifest, "nodes").values())
    entities = sum(1 for n in nodes if _get(n, "resource_type") == "entity")
    sources = sum(1 for n in nodes if _get(n, "resource_type") == "source")
    relationships = sum(len(_get(n, "foreign_keys")) for n in nodes)
    print("Compiled %d entities, %d sources, %d relationships"
          % (entities, sources, relationships))
    return 0


def _compiled(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    if not outcome.ok:
        print_diagnostics(outcome.diagnostics, sys.stdout)
    return ctx, outcome


def _cmd_ls(args, repo_root):
    ctx, outcome = _compiled(args, repo_root)
    if not outcome.ok:
        return 1
    selector_engine = _load("selector-engine", "selector_engine", repo_root)
    previous = None
    if args.state:
        state_compare = _load("state-compare", "state_compare", repo_root)
        previous = state_compare.load_state(args.state, repo_root=repo_root)
    manifest = outcome.manifest
    try:
        selected = selector_engine.select(
            manifest, _flatten(args.select), _flatten(args.exclude),
            previous=previous, repo_root=repo_root)
    except selector_engine.SelectorError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    nodes = _get(manifest, "nodes")
    if args.output == "json":
        rows = []
        for uid in selected:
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
    field = {"name": "name", "id": "unique_id", "path": "original_file_path"}[args.output]
    for uid in selected:
        print(_get(nodes[uid], field))
    return 0


def _cmd_lint(args, repo_root):
    ctx, outcome = _compiled(args, repo_root)
    if not outcome.ok:
        return 1
    selector_engine = _load("selector-engine", "selector_engine", repo_root)
    model_linter = _load("model-linter", "model_linter", repo_root)
    try:
        selected = set(selector_engine.select(
            outcome.manifest, _flatten(args.select), _flatten(args.exclude),
            repo_root=repo_root))
        findings = model_linter.lint(outcome.manifest, _get(ctx.project, "lint"))
    except (selector_engine.SelectorError, model_linter.LintConfigError) as exc:
        print(str(exc), file=sys.stderr)
        return 3
    findings = [f for f in findings if _get(f, "node") in selected]
    errors = 0
    warnings = 0
    for f in findings:
        severity = _get(f, "severity")
        location = _get(f, "node")
        column = _get(f, "column")
        if column is not None:
            location = "%s.%s" % (location, column)
        print("%s %s %s: %s" % (severity, _get(f, "rule"), location, _get(f, "message")))
        errors += severity == "error"
        warnings += severity == "warn"
    print("%d error(s), %d warning(s)" % (errors, warnings))
    return 1 if errors else 0


def _cmd_deps(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    package_manager = _load("package-manager", "package_manager", repo_root)
    try:
        installed = package_manager.install(
            ctx.project, upgrade=args.upgrade, repo_root=repo_root)
    except package_manager.PackageError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    for pkg in installed:
        commit = _get(pkg, "commit")
        suffix = " %s" % commit if commit else ""
        print("Installed %s (%s%s)" % (_get(pkg, "name"), _get(pkg, "kind"), suffix))
    if not installed:
        print("No packages to install")
    return 0


def _cmd_clean(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    packages_dir = os.path.join(ctx.project_dir, _get(ctx.project, "packages_install_path"))
    for path in (ctx.target_dir, packages_dir):
        if os.path.isdir(path):
            shutil.rmtree(path)
            print("Removed %s" % path)
    return 0


def _cmd_schema(args, repo_root):
    model_schema = _load("model-schema", "model_schema", repo_root)
    print(json.dumps(model_schema.json_schema(), indent=2))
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
    except SystemExit as exc:
        return 0 if exc.code == 0 else 3
    project_config = _load("project-config", "project_config", repo_root)
    try:
        return _VERBS[args.verb](args, repo_root)
    except project_config.ConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 3
