"""Read-only source: the RxLive MySQL/MariaDB read replica in AWS.

Connection settings (environment):
  CRE_DB_URL              SQLAlchemy URL, e.g. mysql+pymysql://cre_ro@replica.host:3306/rxlive
  CRE_DB_SECRET_ID        or: AWS Secrets Manager secret (RDS JSON: host, port, username, password, dbname)
  CRE_SURESCRIPTS_DB_URL  optional second database for the Surescripts tables (Laravel's
                          `surescript_connection`); defaults to the main connection
  CRE_SURESCRIPTS_DB_SECRET_ID  same, via Secrets Manager
  CRE_DB_SSL_CA           path to the RDS CA bundle; enables TLS
  CRE_DB_STATEMENT_TIMEOUT_S  optional per-statement timeout
  AWS_REGION              region for Secrets Manager

Safety: every statement must be a single SELECT/WITH, and MySQL sessions are opened
READ ONLY. Use a database user with SELECT grants only; these checks are a second line of defence.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd

from .base import Inputs, frame_fingerprint, to_contract_strings

SQL_DIR = Path(__file__).resolve().parents[3] / "sql" / "mysql"
SURESCRIPTS_TABLES = {"fills", "data_status"}
_COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)


class UnsafeStatement(ValueError):
    pass


def assert_read_only(sql: str) -> str:
    body = _COMMENT.sub(" ", sql).strip().rstrip(";").strip()
    if ";" in body:
        raise UnsafeStatement("multiple statements are not allowed")
    first = body.split(None, 1)[0].upper() if body else ""
    if first not in {"SELECT", "WITH"}:
        raise UnsafeStatement(f"only SELECT/WITH statements may run against the replica (got {first or 'empty'})")
    # REPLACE() and CHARACTER SET are legitimate inside a SELECT, so they are not listed.
    banned = re.search(r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|CALL|"
                       r"HANDLER|LOCK|UNLOCK|RENAME|INTO\s+OUTFILE|INTO\s+DUMPFILE|FOR\s+UPDATE)\b",
                       body, re.I)
    if banned:
        raise UnsafeStatement(f"keyword not allowed in a read-only query: {banned.group(0)}")
    return body


def _secret_url(secret_id: str) -> str:
    import boto3
    from sqlalchemy.engine import URL
    sm = boto3.client("secretsmanager", region_name=os.getenv("AWS_REGION"))
    s = json.loads(sm.get_secret_value(SecretId=secret_id)["SecretString"])
    return URL.create("mysql+pymysql", username=s["username"], password=s["password"], host=s["host"],
                      port=int(s.get("port", 3306)), database=s.get("dbname") or s.get("database"))


def url_from_env(prefix: str = "CRE_DB") -> str | None:
    if os.getenv(f"{prefix}_URL"):
        return os.environ[f"{prefix}_URL"]
    if os.getenv(f"{prefix}_SECRET_ID"):
        return _secret_url(os.environ[f"{prefix}_SECRET_ID"])
    return None


def make_engine(url):
    from sqlalchemy import create_engine, event
    connect_args = {}
    if os.getenv("CRE_DB_SSL_CA") and str(url).startswith("mysql"):
        connect_args["ssl"] = {"ca": os.environ["CRE_DB_SSL_CA"]}
    eng = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
    if eng.dialect.name == "mysql":
        @event.listens_for(eng, "connect")
        def _ro(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            if os.getenv("CRE_DB_STATEMENT_TIMEOUT_S"):  # MySQL: max_execution_time (ms); MariaDB: max_statement_time (s)
                secs = int(os.environ["CRE_DB_STATEMENT_TIMEOUT_S"])
                try:
                    cur.execute("SET SESSION max_execution_time = %d" % (secs * 1000))
                except Exception:
                    cur.execute("SET SESSION max_statement_time = %d" % secs)
            cur.close()
    return eng


@dataclass
class Scope:
    """Which patients to pull. Empty affiliate list = every affiliate."""
    affiliate_ids: list[int] = field(default_factory=list)
    excluded_org_ids: list[int] = field(default_factory=list)
    dx_include_deleted: bool = False

    def params(self) -> dict:
        return {"no_affiliate_filter": 0 if self.affiliate_ids else 1,
                "affiliate_ids": self.affiliate_ids or [-1],
                "excluded_org_ids": self.excluded_org_ids or [-1]}


class ReplicaSource:
    def __init__(self, engine=None, surescripts_engine=None, scope: Scope | None = None,
                 ndc_gpi_map: str | Path | None = None, sql_dir: Path = SQL_DIR, chunksize: int = 250_000):
        if engine is None:
            url = url_from_env("CRE_DB")
            if not url:
                raise RuntimeError("Set CRE_DB_URL or CRE_DB_SECRET_ID to read from the replica")
            engine = make_engine(url)
        if surescripts_engine is None:
            ss_url = url_from_env("CRE_SURESCRIPTS_DB")
            surescripts_engine = make_engine(ss_url) if ss_url else engine
        self.engine, self.ss_engine = engine, surescripts_engine
        self.scope = scope or Scope()
        self.ndc_gpi_map = ndc_gpi_map
        self.sql_dir = Path(sql_dir)
        self.chunksize = chunksize

    def query(self, name: str, **params) -> pd.DataFrame:
        from sqlalchemy import bindparam, text
        sql = assert_read_only((self.sql_dir / f"{name}.sql").read_text())
        stmt = text(sql)
        for p in ("affiliate_ids", "excluded_org_ids"):
            if f":{p}" in sql:
                stmt = stmt.bindparams(bindparam(p, expanding=True))
        used = {k: v for k, v in params.items() if f":{k}" in sql}
        eng = self.ss_engine if name in SURESCRIPTS_TABLES else self.engine
        with eng.connect() as conn:
            chunks = list(pd.read_sql(stmt, conn, params=used, chunksize=self.chunksize))
        df = pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame()
        return to_contract_strings(df)

    def load(self, run_date: date, year: int) -> Inputs:
        common = self.scope.params()
        patients = self.query("patients", **common)
        fills = self.query("fills", start_date=str(date(year - 1, 1, 1)), end_date=str(run_date), **common)
        dx = self.query("diagnoses", include_deleted=int(self.scope.dx_include_deleted), **common)
        status = self.query("data_status", **common)
        fills = self._attach_gpi(fills)
        meta = {"source": "read_replica", "dialect": self.engine.dialect.name,
                "scope": {"affiliate_ids": self.scope.affiliate_ids, "excluded_org_ids": self.scope.excluded_org_ids,
                          "dx_include_deleted": self.scope.dx_include_deleted},
                "fill_window": [str(date(year - 1, 1, 1)), str(run_date)]}
        prov = {k: frame_fingerprint(v, **meta) for k, v in
                {"patients": patients, "fills": fills, "dx": dx, "data_status": status}.items()}
        return Inputs(patients, fills, dx, status, prov)

    def _attach_gpi(self, fills: pd.DataFrame) -> pd.DataFrame:
        """The replica has NDCs only. The domo_gpi drug reference also needs GPI14, from a licensed
        Medispan NDC->GPI crosswalk (CSV with columns ndc, gpi14)."""
        if fills.empty or not self.ndc_gpi_map:
            if "gpi14" not in fills:
                fills["gpi14"] = ""
            return fills
        xw = pd.read_csv(self.ndc_gpi_map, dtype=str)[["ndc", "gpi14"]]
        xw["ndc"] = xw["ndc"].str.replace("-", "", regex=False).str.zfill(11)
        key = fills["ndc"].fillna("").str.replace("-", "", regex=False).str.zfill(11)
        return fills.assign(_k=key).merge(xw.drop_duplicates("ndc"), left_on="_k", right_on="ndc",
                                          how="left", suffixes=("", "_xw")).drop(columns=["_k", "ndc_xw"]).fillna({"gpi14": ""})
