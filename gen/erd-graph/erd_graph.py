"""ERD graph: nodes and edges built from a manifest for diagrams and the docs viewer."""


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        value = obj.get(key)
    else:
        value = getattr(obj, key, None)
    return default if value is None else value


def _relation_key(node):
    database = _get(node, "database")
    schema = _get(node, "schema")
    name = _get(node, "name")
    if database:
        return "%s.%s.%s" % (database, schema, name)
    return "%s.%s" % (schema, name)


def _default_dbt():
    return {"sources": [], "models": []}


def _build_node(node_id, node):
    pk_cols = set(_get(_get(node, "primary_key"), "columns", []) if _get(node, "primary_key") is not None else [])
    unique_cols = set()
    for uk in _get(node, "unique_keys", []):
        cols = _get(uk, "columns", [])
        if len(cols) == 1:
            unique_cols.add(cols[0])
    fk_cols = set()
    for fk in _get(node, "foreign_keys", []):
        fk_cols.update(_get(fk, "columns", []))
    columns = []
    for col in _get(node, "columns", []):
        name = _get(col, "name")
        columns.append({
            "name": name,
            "type": _get(col, "type"),
            "nullable": _get(col, "nullable", True),
            "pk": name in pk_cols,
            "fk": name in fk_cols,
            "unique": name in unique_cols,
            "description": _get(col, "description", ""),
            "classification": _get(col, "classification"),
        })
    return {
        "id": node_id,
        "name": _get(node, "name"),
        "schema": _get(node, "schema"),
        "database": _get(node, "database"),
        "package": _get(node, "package"),
        "resource_type": _get(node, "resource_type"),
        "relation_key": _relation_key(node),
        "subject_area": _get(node, "subject_area"),
        "tags": list(_get(node, "tags", [])),
        "owner": _get(node, "owner"),
        "description": _get(node, "description", ""),
        "columns": columns,
        "change": None,
        "dbt": _default_dbt(),
    }


def build_graph(manifest, *, plan=None, dbt_links=None):
    manifest_nodes = _get(manifest, "nodes", {})
    entries = []
    for key, node in manifest_nodes.items():
        entries.append((_get(node, "unique_id", key), node))
    all_ids = set(node_id for node_id, _ in entries)

    enforcement = {}
    changes = {}
    dropped = []
    if plan is not None:
        enforcement = plan.get("enforcement") or {}
        for step in plan.get("steps") or []:
            kind = step.get("kind")
            uid = step.get("unique_id")
            if kind == "create_table":
                changes[uid] = "added"
            elif changes.get(uid) != "added":
                changes[uid] = "changed"
            if kind == "drop_table":
                dropped.append(step.get("relation_key"))

    nodes = []
    edges = []
    for node_id, node in entries:
        if _get(node, "resource_type") not in ("entity", "source"):
            continue
        out = _build_node(node_id, node)
        out["change"] = changes.get(node_id)
        nodes.append(out)
        for fk in _get(node, "foreign_keys", []):
            target = _get(fk, "ref_unique_id")
            if target not in all_ids:
                continue
            name = _get(fk, "name")
            edges.append({
                "id": "%s|%s" % (node_id, name),
                "source": node_id,
                "target": target,
                "name": name,
                "columns": list(_get(fk, "columns", [])),
                "referenced_columns": list(_get(fk, "referenced_columns", [])),
                "cardinality": _get(fk, "cardinality", "many_to_one"),
                "optional": _get(fk, "optional", False),
                "mode": (enforcement.get(node_id) or {}).get(name),
                "change": None,
            })

    for rkey in dropped:
        parts = rkey.split(".")
        nodes.append({
            "id": "dropped:%s" % rkey,
            "name": parts[-1],
            "schema": parts[-2],
            "database": None,
            "package": None,
            "resource_type": "entity",
            "relation_key": rkey,
            "subject_area": None,
            "tags": [],
            "owner": None,
            "description": "",
            "columns": [],
            "change": "dropped",
            "dbt": _default_dbt(),
        })

    if dbt_links is not None:
        for out in nodes:
            if out["relation_key"] in dbt_links:
                out["dbt"] = dbt_links[out["relation_key"]]

    nodes.sort(key=lambda n: n["id"])
    edges.sort(key=lambda e: e["id"])

    def _distinct(field):
        return sorted(set(n[field] for n in nodes if n[field] is not None))

    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": _distinct("subject_area"),
        "schemas": _distinct("schema"),
        "packages": _distinct("package"),
    }
