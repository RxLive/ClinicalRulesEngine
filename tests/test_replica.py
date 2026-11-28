"""Read-replica source: the shipped SQL runs against an in-memory SQLite copy of the replica
schema (synthetic rows only), and the engine gives the same answer as from file extracts."""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

sqlalchemy = pytest.importorskip("sqlalchemy")

from cre.sources.replica import SQL_DIR, ReplicaSource, Scope, UnsafeStatement, assert_read_only  # noqa: E402

from .conftest import NDC, fill, patient  # noqa: E402

SCHEMA = """
CREATE TABLE organizations (id INTEGER PRIMARY KEY, name TEXT, rx_id TEXT);
CREATE TABLE organization_affiliates (id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE organization_offices (id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE patient_info (patient_id INTEGER, dob TEXT, gender TEXT, patient_status TEXT);
CREATE TABLE consultations (id INTEGER PRIMARY KEY, patient_id INTEGER, organization_id INTEGER,
  organization_affiliate_id INTEGER, organization_office_id INTEGER, ehr_account_number TEXT,
  current_status_id INTEGER, deleted_at TEXT);
CREATE TABLE sure_scripts_patient_medications (id INTEGER PRIMARY KEY, patient_id INTEGER, drug_description TEXT,
  drug_product_code TEXT, drug_product_code_qualifier TEXT, quantity REAL, days_supply INTEGER, written_date TEXT,
  last_fill_date TEXT, sold_date TEXT, pharmacy_ncpdpid TEXT, source_qualifier TEXT, fill_number TEXT, updated_at TEXT);
CREATE TABLE sure_scripts_patient_file_patients (id INTEGER PRIMARY KEY, patient_id INTEGER, created_at TEXT,
  response_received INTEGER, response_received_on TEXT, surescripts_error TEXT);
CREATE TABLE fhir_patient_condition (id INTEGER PRIMARY KEY, patient_id INTEGER, asserter_date TEXT, deleted_at TEXT);
CREATE TABLE fhir_codeable_concepts (id INTEGER PRIMARY KEY, resourceable_type INTEGER, resourceable_id INTEGER,
  code TEXT, type TEXT);
"""


@pytest.fixture
def replica(tmp_path):
    eng = sqlalchemy.create_engine(f"sqlite:///{tmp_path / 'replica.db'}")
    raw = eng.raw_connection()
    raw.executescript(SCHEMA)
    raw.executescript("""
    INSERT INTO organizations VALUES (1,'United Healthcare','RX1'), (2,'Excluded Org','RX2');
    INSERT INTO organization_affiliates VALUES (164,'UHC STARs'), (999,'Other');
    INSERT INTO organization_offices VALUES (10,'Main');
    INSERT INTO patient_info VALUES (101,'1950-06-01','F','active'), (102,'1950-06-01','M','active'),
                                    (103,'1950-06-01','F','active'), (104,'1950-06-01','F','active');
    -- 101: older consult in another affiliate, latest in 164 -> kept, attributes from consult 2
    INSERT INTO consultations VALUES (1,101,1,999,NULL,'OLD',NULL,NULL), (2,101,1,164,10,'EHR101',NULL,NULL);
    -- 102: latest consult deceased; 103: excluded org; 104: latest consult soft-deleted -> falls back to consult 5
    INSERT INTO consultations VALUES (3,102,1,164,NULL,'EHR102',277,NULL), (4,103,2,164,NULL,'EHR103',NULL,NULL),
                                     (5,104,1,164,NULL,'EHR104',NULL,NULL), (6,104,1,999,NULL,'GONE',NULL,'2026-01-01');
    INSERT INTO sure_scripts_patient_file_patients VALUES
      (1,101,'2026-10-01',1,'2026-10-01 05:00:00',NULL), (2,101,'2026-11-01',1,'2026-11-01 05:00:00','timeout'),
      (3,104,'2026-11-01',1,'2026-11-01 06:00:00','');
    INSERT INTO fhir_patient_condition VALUES (1,101,'2025-03-01',NULL), (2,101,NULL,'2026-02-01'), (3,104,NULL,NULL);
    INSERT INTO fhir_codeable_concepts VALUES (1,3,1,'N18.6','code_icd10'), (2,3,2,'K74.60','code_icd10'),
                                              (3,3,3,'12345','code_snomed');
    """)
    rows, i = [], 0
    for pid in (101, 104):
        for d in ["2026-01-05", "2026-02-04", "2026-03-06", "2026-06-01", "2026-09-01"]:
            i += 1
            rows.append((i, pid, "Metformin", NDC["METFORMIN"], "ND", 30, 30, d, d, d, "PH1", "PY", None, d))
    rows.append((99, 101, "Metformin", NDC["METFORMIN"], "ND", 30, 30, "2023-12-01", "2023-12-01", None, "PH1", "PY", None, None))
    rows.append((98, 101, "Compound", "ABC", "ZZ", 30, 30, "2026-01-05", "2026-01-05", None, "PH1", "P2", "1", None))
    raw.executemany("INSERT INTO sure_scripts_patient_medications VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    raw.commit()
    raw.close()
    return eng


def test_shipped_sql_passes_read_only_guard():
    for f in SQL_DIR.glob("*.sql"):
        assert_read_only(f.read_text())


@pytest.mark.parametrize("sql", [
    "DELETE FROM consultations",
    "SELECT 1; DROP TABLE consultations",
    "SELECT * FROM consultations INTO OUTFILE '/tmp/x'",
    "SELECT * FROM consultations FOR UPDATE",
    "WITH x AS (SELECT 1) UPDATE consultations SET id = 1",
    "-- comment only",
])
def test_guard_rejects_writes(sql):
    with pytest.raises(UnsafeStatement):
        assert_read_only(sql)


def test_guard_allows_lookalike_column_names():
    assert_read_only("SELECT updated_at, deleted_at, created_at, REPLACE(code, '.', '') FROM t")


def test_population_rules(replica):
    i = ReplicaSource(engine=replica, scope=Scope(excluded_org_ids=[2])).load(date(2026, 11, 27), 2026)
    p = i.patients.set_index("patient_id")
    assert set(p.index) == {"101", "102", "104"}                     # 103 excluded org
    assert p.loc["101", "ehr_account_number"] == "EHR101"            # highest consult ID wins
    assert p.loc["101", "affiliate"] == "UHC STARs" and p.loc["101", "office"] == "Main"
    assert p.loc["102", "stop_status"] == "deceased"
    assert p.loc["104", "ehr_account_number"] == "EHR104"            # soft-deleted consult ignored


def test_affiliate_scope(replica):
    i = ReplicaSource(engine=replica, scope=Scope(affiliate_ids=[999])).load(date(2026, 11, 27), 2026)
    assert i.patients.empty and i.fills.empty


def test_fills_window_and_mapping(replica):
    f = ReplicaSource(engine=replica).load(date(2026, 11, 27), 2026).fills
    assert f["fill_date"].min() >= "2025-01-01"                      # 2023 fill outside the PY+CY window
    comp = f[f["drug_product_code"] == "ABC"].iloc[0]
    assert comp["ndc"] == "" and comp["source_type"] == "P2"         # non-NDC codes never become NDCs
    assert set(f.loc[f["ndc"] != "", "ndc"]) == {NDC["METFORMIN"]}


def test_diagnoses_and_status(replica):
    i = ReplicaSource(engine=replica).load(date(2026, 11, 27), 2026)
    assert set(map(tuple, i.dx[["patient_id", "code"]].values)) == {("101", "N18.6")}
    j = ReplicaSource(engine=replica, scope=Scope(dx_include_deleted=True)).load(date(2026, 11, 27), 2026)
    assert ("101", "K74.60") in set(map(tuple, j.dx[["patient_id", "code"]].values))
    s = i.data_status.set_index("patient_id")
    assert s.loc["101", "last_status"] == "failed" and s.loc["101", "last_success_date"].startswith("2026-10-01")
    assert s.loc["104", "last_status"] == "success"


def test_provenance_is_recorded(replica):
    a = ReplicaSource(engine=replica).load(date(2026, 11, 27), 2026)
    b = ReplicaSource(engine=replica).load(date(2026, 11, 27), 2026)
    assert a.provenance["fills"]["sha256"] == b.provenance["fills"]["sha256"]
    assert a.provenance["fills"]["source"] == "read_replica" and a.provenance["fills"]["rows"] == len(a.fills)


@pytest.mark.parametrize("profile", ["domo_parity", "v1_1_agreed"])
def test_engine_same_result_from_replica_and_files(replica, engine, tmp_path, profile):
    xw = tmp_path / "ndc_gpi.csv"
    pd.DataFrame({"ndc": [NDC["METFORMIN"]], "gpi14": [NDC["METFORMIN"]]}).to_csv(xw, index=False)
    i = ReplicaSource(engine=replica, ndc_gpi_map=xw).load(date(2026, 11, 27), 2026)
    from_replica = engine(profile, i.patients.to_dict("records"), i.fills.to_dict("records"),
                          dx=list(map(tuple, i.dx[["patient_id", "code"]].values)))

    pts = [patient("101"), patient("102", gender="M", stop="deceased"), patient("104")]
    fills = [fill(pid, "METFORMIN", d) for pid in ("101", "104")
             for d in ["2026-01-05", "2026-02-04", "2026-03-06", "2026-06-01", "2026-09-01"]]
    from_files = engine(profile, pts, fills, dx=[("101", "N18.6")])

    cols = [c for c in from_files.patients.columns if c.startswith(("d08", "d09", "d10", "supd", "pdc"))
            or c in ("patient_id", "consReasons", "rank")]
    cols = [c for c in cols if c in from_replica.patients.columns]
    a = from_replica.patients[cols].sort_values("patient_id").reset_index(drop=True).astype(str)
    b = from_files.patients[cols].sort_values("patient_id").reset_index(drop=True).astype(str)
    assert len(cols) > 5 and "104" in set(b["patient_id"])         # the comparison is not vacuous
    pd.testing.assert_frame_equal(a, b)
    assert len(from_replica.call_list) == len(from_files.call_list)
