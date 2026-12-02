"""Integrity tests: build and run one violating-row count per constraint."""

import importlib.util
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class IntegrityTest:
    name: str = None
    unique_id: str = None
    kind: str = None
    constraint: str = None
    mode: str = None
    sql: str = None


@dataclass
class TestResult:
    name: str = None
    unique_id: str = None
    kind: str = None
    constraint: str = None
    mode: str = None
    sql: str = None
    status: str = None
    failures: int = 0
    sample: List[Dict[str, Any]] = field(default_factory=list)
    message: str = ""


@dataclass
class TestRun:
    results: List[TestResult] = field(default_factory=list)
    summary: Dict[str, int] = field(default_factory=dict)
    status: str = None


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    current = here
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def _find_module_file(directory, module_name):
    flat = os.path.join(directory, module_name + ".py")
    if os.path.isfile(flat):
        return flat
    return os.path.join(directory, module_name, "__init__.py")


def _load_dependency(repo_root, slug, module_name):
    directory = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            directory = candidate
    if directory is None:
        directory = os.path.join(_tool_root() or "", "gen", slug)
    path = _find_module_file(directory, module_name)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    if path.endswith("__init__.py"):
        spec = importlib.util.spec_from_file_location(
            module_name, path, submodule_search_locations=[os.path.dirname(path)]
        )
    else:
        spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _constraints_by_name(node, dialect):
    found = {}
    pk = _get(node, "primary_key")
    if pk is not None:
        found[_get(pk, "name")] = pk
    for group in ("unique_keys", "foreign_keys", "checks"):
        for k in _get(node, group) or []:
            found[_get(k, "name")] = k
    for k in dialect.accepted_value_checks(node) or []:
        found[_get(k, "name")] = k
    return found


def build_tests(manifest, modes, dialect, *, select=None, include_native=False, repo_root=None):
    dialect_core = _load_dependency(repo_root, "dialect-core", "dialect_core")
    dialect.bind(manifest)
    nodes = _get(manifest, "nodes") or {}
    tests = []
    for uid, node in nodes.items():
        if _get(node, "resource_type") != "entity" and uid not in modes:
            continue
        if select is not None and uid not in select:
            continue
        entity_name = _get(node, "name")
        node_modes = modes.get(uid) or {}
        resolved = dialect_core.resolve_enforcement(node, dialect.capabilities)
        kinds = _get(resolved, "kinds") or {}
        constraints = _constraints_by_name(node, dialect)
        for cname, mode in node_modes.items():
            if mode == "native" and not include_native:
                continue
            kind = kinds[cname]
            tests.append(IntegrityTest(
                name="%s__%s__%s" % (kind, entity_name, cname),
                unique_id=uid,
                kind=kind,
                constraint=cname,
                mode=mode,
                sql=dialect.integrity_query(node, kind, constraints[cname]),
            ))
        if include_native:
            for column in _get(node, "columns") or []:
                if _get(column, "nullable"):
                    continue
                col_name = _get(column, "name")
                tests.append(IntegrityTest(
                    name="not_null__%s__%s" % (entity_name, col_name),
                    unique_id=uid,
                    kind="not_null",
                    constraint=col_name,
                    mode="native",
                    sql=dialect.integrity_query(node, "not_null", column),
                ))
    tests.sort(key=lambda t: (t.unique_id, t.name))
    return tests


def run_tests(tests, connection, dialect, *, sample_size=5):
    results = []
    for test in tests:
        base = dict(
            name=test.name,
            unique_id=test.unique_id,
            kind=test.kind,
            constraint=test.constraint,
            mode=test.mode,
            sql=test.sql,
        )
        try:
            rows = connection.query(dialect.count_query(test.sql))
            count = int(rows[0]["dmt_count"])
            if count == 0:
                result = TestResult(status="pass", failures=0, sample=[], message="", **base)
            else:
                sample = connection.query(dialect.limit_query(test.sql, sample_size))
                result = TestResult(
                    status="fail",
                    failures=count,
                    sample=list(sample),
                    message="%d violating rows" % count,
                    **base
                )
        except Exception as exc:
            result = TestResult(status="error", failures=0, sample=[], message=str(exc), **base)
        results.append(result)
    summary = {"pass": 0, "fail": 0, "error": 0}
    for r in results:
        summary[r.status] += 1
    status = "pass" if all(r.status == "pass" for r in results) else "fail"
    return TestRun(results=results, summary=summary, status=status)
