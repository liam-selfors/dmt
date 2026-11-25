"""Warehouse connectors: one uniform Connection over ten adapter types."""

import importlib
import importlib.util
import os
import sys
import time

_DRIVERS = {
    "duckdb": ("duckdb", "duckdb"),
    "postgres": ("psycopg", "psycopg"),
    "redshift": ("redshift_connector", "redshift_connector"),
    "snowflake": ("snowflake.connector", "snowflake-connector-python"),
    "bigquery": ("google.cloud.bigquery", "google-cloud-bigquery"),
    "databricks": ("databricks.sql", "databricks-sql-connector"),
    "sqlserver": ("pyodbc", "pyodbc"),
    "synapse": ("pyodbc", "pyodbc"),
    "fabric": ("pyodbc", "pyodbc"),
    "oracle": ("oracledb", "oracledb"),
}

_PYODBC = ("sqlserver", "synapse", "fabric")


class ConnectionFailed(Exception):
    pass


class QueryError(Exception):
    def __init__(self, sql, message):
        super().__init__(message)
        self.sql = sql
        self.message = message


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    cur = here
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def _load_dep(slug, name, repo_root):
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root() or "", "gen", slug)
    pkg_init = os.path.join(base, name, "__init__.py")
    is_pkg = os.path.isfile(pkg_init)
    path = pkg_init if is_pkg else os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    if existing is not None:
        efile = getattr(existing, "__file__", None)
        if efile and os.path.realpath(efile) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path,
        submodule_search_locations=[os.path.dirname(path)] if is_pkg else None,
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def driver_for(adapter_type):
    if adapter_type not in _DRIVERS:
        raise ValueError(f"unknown adapter type: {adapter_type}")
    return _DRIVERS[adapter_type][1]


def _present(**kwargs):
    return {k: v for k, v in kwargs.items() if v is not None}


def _require(creds, key, adapter_type):
    if creds.get(key) is None:
        raise ConnectionFailed(
            f"missing required connection key '{key}' for the {adapter_type} adapter"
        )
    return creds[key]


def _yn(value):
    return "yes" if value else "no"


def _opener(adapter_type, mod, creds, db, T):
    """Validate required keys and return a callable that opens the raw connection."""
    if adapter_type == "duckdb":
        def open_duckdb():
            raw = mod.connect(
                database=creds.get("path") or ":memory:",
                read_only=bool(creds.get("read_only")),
            )
            for ext in creds.get("extensions") or []:
                raw.execute(f"INSTALL {ext}")
                raw.execute(f"LOAD {ext}")
            return raw
        return open_duckdb

    if adapter_type == "postgres":
        dsn = creds.get("dsn")
        if dsn is None:
            _require(creds, "host", adapter_type)

        def open_pg():
            if dsn is not None:
                raw = mod.connect(dsn, application_name="dmt",
                                  connect_timeout=T, autocommit=True)
            else:
                raw = mod.connect(**_present(
                    host=creds.get("host"),
                    port=creds.get("port") or 5432,
                    user=creds.get("user"),
                    password=creds.get("password"),
                    dbname=db,
                    sslmode=creds.get("sslmode"),
                    application_name="dmt",
                    connect_timeout=T,
                    autocommit=True,
                ))
            raw.autocommit = True
            return raw
        return open_pg

    if adapter_type == "redshift":
        iam = bool(creds.get("iam"))
        if iam:
            _require(creds, "cluster_identifier", adapter_type)
        else:
            _require(creds, "host", adapter_type)

        def open_rs():
            if iam:
                kwargs = _present(
                    iam=True,
                    cluster_identifier=creds.get("cluster_identifier"),
                    db_user=creds.get("db_user"),
                    region=creds.get("region"),
                    profile=creds.get("profile"),
                    database=db,
                    timeout=T,
                )
            else:
                kwargs = _present(
                    host=creds.get("host"),
                    port=creds.get("port") or 5439,
                    user=creds.get("user"),
                    password=creds.get("password"),
                    database=db,
                    timeout=T,
                )
            raw = mod.connect(**kwargs)
            raw.autocommit = True
            return raw
        return open_rs

    if adapter_type == "snowflake":
        _require(creds, "account", adapter_type)
        _require(creds, "user", adapter_type)

        def open_sf():
            raw = mod.connect(**_present(
                account=creds.get("account"),
                user=creds.get("user"),
                password=creds.get("password"),
                private_key_file=creds.get("private_key_path"),
                private_key_file_pwd=creds.get("private_key_passphrase"),
                authenticator=creds.get("authenticator"),
                role=creds.get("role"),
                warehouse=creds.get("warehouse"),
                database=db,
                login_timeout=T,
                autocommit=True,
                session_parameters={"QUERY_TAG": "dmt"},
            ))
            raw.autocommit(True)
            return raw
        return open_sf

    if adapter_type == "bigquery":
        _require(creds, "project", adapter_type)
        method = creds.get("method") or "oauth"
        if method == "service-account":
            _require(creds, "keyfile", adapter_type)
        elif method == "service-account-json":
            _require(creds, "keyfile_json", adapter_type)

        def open_bq():
            project = creds.get("project")
            location = creds.get("location")
            if method == "service-account":
                return mod.Client.from_service_account_json(
                    creds.get("keyfile"), project=project, location=location)
            if method == "service-account-json":
                return mod.Client.from_service_account_info(
                    creds.get("keyfile_json"), project=project, location=location)
            return mod.Client(project=project, location=location)
        return open_bq

    if adapter_type == "databricks":
        _require(creds, "host", adapter_type)
        _require(creds, "http_path", adapter_type)

        def open_dbx():
            raw = mod.connect(**_present(
                server_hostname=creds.get("host"),
                http_path=creds.get("http_path"),
                access_token=creds.get("token"),
                client_id=creds.get("client_id"),
                client_secret=creds.get("client_secret"),
                catalog=db,
            ))
            raw.autocommit = True
            return raw
        return open_dbx

    if adapter_type in _PYODBC:
        _require(creds, "server", adapter_type)
        encrypt = creds.get("encrypt")
        trust = creds.get("trust_cert")
        parts = [
            "DRIVER={%s}" % (creds.get("driver") or "ODBC Driver 18 for SQL Server"),
            f"SERVER={creds.get('server')},{creds.get('port') or 1433}",
            f"DATABASE={db}",
            f"Encrypt={_yn(True if encrypt is None else encrypt)}",
            f"TrustServerCertificate={_yn(False if trust is None else trust)}",
        ]
        auth = creds.get("authentication")
        if auth is None:
            parts.append(f"UID={creds.get('user')}")
            parts.append(f"PWD={creds.get('password')}")
        else:
            parts.append(f"Authentication={auth}")
            if auth == "ActiveDirectoryServicePrincipal":
                parts.append(f"UID={creds.get('client_id')}")
                parts.append(f"PWD={creds.get('client_secret')}")
        conn_str = ";".join(parts)

        def open_odbc():
            raw = mod.connect(conn_str, timeout=T)
            raw.autocommit = True
            return raw
        return open_odbc

    # oracle
    _require(creds, "user", adapter_type)
    _require(creds, "password", adapter_type)
    dsn = creds.get("dsn")
    if dsn is None:
        _require(creds, "host", adapter_type)
        _require(creds, "service_name", adapter_type)
        dsn = f"{creds.get('host')}:{creds.get('port') or 1521}/{creds.get('service_name')}"

    def open_ora():
        raw = mod.connect(user=creds.get("user"), password=creds.get("password"),
                          dsn=dsn, tcp_connect_timeout=T)
        raw.autocommit = True
        return raw
    return open_ora


def connect(target, *, repo_root=None):
    log_mod = _load_dep("dmt-logging", "dmt_logging", repo_root)
    adapter_type = _get(target, "type")
    module_name = _DRIVERS[adapter_type][0] if adapter_type in _DRIVERS else None
    package = driver_for(adapter_type)
    try:
        mod = importlib.import_module(module_name)
    except ImportError:
        raise ConnectionFailed(f"install {package} to use the {adapter_type} adapter")
    creds = _get(target, "credentials") or {}
    db = _get(target, "database")
    T = creds.get("connect_timeout")
    opener = _opener(adapter_type, mod, creds, db, T)
    retries = creds.get("connect_retries")
    retries = 1 if retries is None else int(retries)
    last = None
    for attempt in range(retries + 1):
        try:
            raw = opener()
            return Connection(raw, adapter_type, log_mod, mod,
                              creds.get("job_timeout_seconds"))
        except Exception as exc:  # driver error
            last = exc
            if attempt < retries:
                time.sleep(2 ** attempt)
    raise ConnectionFailed(log_mod.redact(str(last)))


def _translate(sql, style):
    out = []
    quote = None
    n = 0
    for ch in sql:
        if quote is not None:
            if ch == quote:
                quote = None
            out.append(ch)
        elif ch in ("'", '"'):
            quote = ch
            out.append(ch)
        elif ch == "?":
            out.append(style(n))
            n += 1
        else:
            out.append(ch)
    return "".join(out)


_STYLES = {
    "duckdb": lambda i: "?",
    "sqlserver": lambda i: "?",
    "synapse": lambda i: "?",
    "fabric": lambda i: "?",
    "postgres": lambda i: "%s",
    "redshift": lambda i: "%s",
    "snowflake": lambda i: "%s",
    "oracle": lambda i: f":{i + 1}",
    "bigquery": lambda i: f"@p{i}",
    "databricks": lambda i: f":p{i}",
}


def _bq_type(value):
    if isinstance(value, bool):
        return "BOOL"
    if isinstance(value, int):
        return "INT64"
    if isinstance(value, float):
        return "FLOAT64"
    return "STRING"


class Connection:
    def __init__(self, raw, adapter_type, log_mod, driver, job_timeout=None):
        self._raw = raw
        self.adapter_type = adapter_type
        self._log = log_mod
        self._driver = driver
        self._job_timeout = job_timeout

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    def _run(self, sql, params, fetch):
        if params is not None:
            sent = _translate(sql, _STYLES[self.adapter_type])
        else:
            sent = sql
        before = time.monotonic()
        error = None
        result = None
        try:
            result = self._dispatch(sent, params, fetch)
        except Exception as exc:  # driver error
            error = exc
        after = time.monotonic()
        self._log.log("debug", "sql.run", sql, adapter=self.adapter_type,
                      sql=sql, duration_ms=int((after - before) * 1000))
        if error is not None:
            message = self._log.redact(str(error))
            self._log.log("debug", "sql.error", message,
                          adapter=self.adapter_type, sql=sql)
            raise QueryError(sql, message)
        return result

    def _dispatch(self, sql, params, fetch):
        if self.adapter_type == "bigquery":
            bq = self._driver
            if params is None:
                job = self._raw.query(sql)
            else:
                cfg = bq.QueryJobConfig(query_parameters=[
                    bq.ScalarQueryParameter(f"p{i}", _bq_type(v), v)
                    for i, v in enumerate(params)
                ])
                job = self._raw.query(sql, job_config=cfg)
            rows = job.result(timeout=self._job_timeout)
            if fetch:
                return [{k.lower(): v for k, v in row.items()} for row in rows]
            return None
        if self.adapter_type == "duckdb":
            cur = self._raw
        else:
            cur = self._raw.cursor()
        if params is None:
            cur.execute(sql)
        elif self.adapter_type == "databricks":
            cur.execute(sql, {f"p{i}": v for i, v in enumerate(params)})
        else:
            cur.execute(sql, list(params))
        if fetch:
            cols = [d[0].lower() for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]
        return None

    def execute(self, sql, params=None):
        self._run(sql, params, False)
        return None

    def query(self, sql, params=None):
        return self._run(sql, params, True)

    def begin(self):
        if self.adapter_type == "bigquery":
            return
        if self.adapter_type == "duckdb":
            self._raw.begin()
        elif self.adapter_type == "snowflake":
            self._raw.autocommit(False)
        else:
            self._raw.autocommit = False

    def _end(self, name):
        if self.adapter_type == "bigquery":
            return
        getattr(self._raw, name)()
        if self.adapter_type == "duckdb":
            return
        if self.adapter_type == "snowflake":
            self._raw.autocommit(True)
        else:
            self._raw.autocommit = True

    def commit(self):
        self._end("commit")

    def rollback(self):
        self._end("rollback")

    def close(self):
        self._raw.close()
