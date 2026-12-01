"""dmt init: scaffold a new dmt project (standard library only)."""

import argparse
import os
import re
import sys

ADAPTER_TYPES = (
    "snowflake",
    "bigquery",
    "redshift",
    "databricks",
    "sqlserver",
    "synapse",
    "fabric",
    "postgres",
    "oracle",
    "duckdb",
)

ADAPTER_KEYS = {
    "postgres": ["host", "port", "user", "password", "dbname", "sslmode"],
    "redshift": ["host", "port", "user", "password", "dbname"],
    "snowflake": ["account", "user", "password", "role", "warehouse", "database"],
    "bigquery": ["project", "location", "method", "keyfile"],
    "databricks": ["host", "http_path", "token", "catalog"],
    "sqlserver": ["server", "port", "database", "user", "password", "driver"],
    "synapse": ["server", "port", "database", "user", "password", "driver"],
    "fabric": ["server", "port", "database", "user", "password", "driver"],
    "oracle": ["user", "password", "dsn"],
}

SECRET_KEYS = ("password", "token", "client_secret", "private_key_passphrase")

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

EXAMPLE_MODEL = """version: 1
entities:
  - name: customer
    description: A customer who places orders.
    columns:
      - name: id
        type: bigint
        primary_key: true
      - name: email
        type: string(320)
        nullable: false
        unique: true
      - name: created_at
        type: timestamp_tz
        default: current_timestamp
  - name: orders
    description: An order placed by a customer.
    columns:
      - name: id
        type: bigint
        primary_key: true
      - name: customer_id
        type: bigint
        nullable: false
        references: "ref('customer')"
      - name: amount
        type: decimal(12,2)
    checks:
      - expression: "amount >= 0"
"""

GITIGNORE = "target/\ndmt_packages/\n*.duckdb\n*.duckdb.wal\n"


def _project_yml(name):
    return (
        "name: %s\n"
        'version: "0.1.0"\n'
        "config-version: 1\n"
        "profile: %s\n"
        'model-paths: ["models"]\n'
    ) % (name, name)


def _profiles_yml(name, adapter):
    lines = [
        "%s:" % name,
        "  target: dev",
        "  outputs:",
        "    dev:",
    ]
    if adapter == "duckdb":
        lines.append("      type: duckdb")
        lines.append("      path: %s.duckdb" % name)
        lines.append("      schema: main")
    else:
        lines.append("      type: %s" % adapter)
        lines.append("      schema: %s" % name)
        for key in ADAPTER_KEYS[adapter]:
            if key in SECRET_KEYS:
                value = "\"{{ env_var('DMT_%s') }}\"" % key.upper()
            else:
                value = "<%s>" % key
            lines.append("      # %s: %s" % (key, value))
    return "\n".join(lines) + "\n"


def _readme(name):
    return (
        "# %s\n"
        "\n"
        "A dmt project.\n"
        "\n"
        "```\n"
        "dmt debug\n"
        "dmt compile\n"
        "dmt plan\n"
        "dmt apply\n"
        "dmt test\n"
        "dmt docs generate\n"
        "```\n"
    ) % name


def _files(name, adapter):
    return {
        "dmt_project.yml": _project_yml(name),
        "models/example.yml": EXAMPLE_MODEL,
        "profiles.yml": _profiles_yml(name, adapter),
        ".gitignore": GITIGNORE,
        "README.md": _readme(name),
    }


def scaffold(name, directory, adapter="duckdb"):
    os.makedirs(directory, exist_ok=True)
    created = []
    for rel, content in _files(name, adapter).items():
        full = os.path.join(directory, *rel.split("/"))
        if os.path.exists(full):
            continue
        parent = os.path.dirname(full)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        created.append(rel)
    return sorted(created)


class _UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _UsageError(message)


def _build_parser():
    parser = _Parser(prog="dmt init", allow_abbrev=False)
    parser.add_argument("name", metavar="NAME", help="Name of the new project")
    parser.add_argument(
        "--adapter",
        metavar="TYPE",
        default="duckdb",
        help="Warehouse adapter of the dev target (default: duckdb)",
    )
    parser.add_argument(
        "--dir",
        metavar="DIR",
        default=None,
        help="Directory to create (default: ./NAME)",
    )
    return parser


def main(argv, *, repo_root=None):
    parser = _build_parser()
    try:
        args = parser.parse_args(list(argv[1:]))
    except _UsageError:
        parser.print_usage(sys.stderr)
        return 3
    except SystemExit:
        return 0
    if not _NAME_RE.match(args.name) or args.adapter not in ADAPTER_TYPES:
        parser.print_usage(sys.stderr)
        return 3
    name = args.name
    directory = args.dir if args.dir is not None else os.path.join(".", name)
    all_files = sorted(_files(name, args.adapter))
    created = scaffold(name, directory, args.adapter)
    for rel in all_files:
        if rel in created:
            print("Created %s" % rel)
        else:
            print("Skipped %s (exists)" % rel)
    print("")
    print("Next steps:")
    print("cd %s" % directory)
    print("dmt debug")
    print("dmt plan")
    return 0
