"""Check ERD coverage and exercise the course SQL on a freshly seeded MariaDB."""

import os
import re
import subprocess
from pathlib import Path

import pytest


DOCS = Path(__file__).resolve().parents[2] / "docs"


def test_diagram_matches_course_schema():
    ddl = (DOCS / "dbms_capstone/ovalens_dbms_complete_mysql.sql").read_text(encoding="utf-8")
    dbml = (DOCS / "diagrams/database_erds/ovalens_dbms_3nf.dbml").read_text(encoding="utf-8")
    guide = (DOCS / "dbms_capstone/README_STUDY_GUIDE.md").read_text(encoding="utf-8")
    tables = dict(re.findall(r"CREATE TABLE (\w+) \((.*?)\) ENGINE", ddl, re.S))
    diagram = dict(re.findall(r"^Table (\w+) \{(.*?)^\}", dbml, re.M | re.S))
    assert tables.keys() == diagram.keys()
    assert len(tables) == 15
    for table, body in tables.items():
        columns = dict(re.findall(
            r"^    (\w+)\s+((?:INT|BIGINT|SMALLINT|TINYINT|DECIMAL|ENUM|CHAR|VARCHAR|DATETIME)\b[^\n]*)",
            body, re.M,
        ))
        diagram_columns = dict(re.findall(r"^  (\w+) (?!\{)([^\n]+)", diagram[table], re.M))
        assert columns.keys() == diagram_columns.keys()
        for key, parent, parent_key in re.findall(r"FOREIGN KEY \((\w+)\)\s+REFERENCES (\w+)\((\w+)\)", body):
            assert f"ref: > {parent}.{parent_key}" in diagram_columns[key]
            mandatory = "NOT NULL" in columns[key]
            assert ("not null" in diagram_columns[key]) == mandatory
            cardinality = r"\|\|" if mandatory else r"\|o"
            assert re.search(rf"^    {parent}\s+{cardinality}(?:--|\.\.)o\{{ {table}\s", guide, re.M)


@pytest.fixture
def course_query():
    client = os.environ.get("OVALENS_COURSE_MYSQL")
    if not client:
        pytest.skip("Set OVALENS_COURSE_MYSQL to a client connected to the seeded course database")
    args = [client]
    defaults = os.environ.get("OVALENS_COURSE_DEFAULTS")
    if defaults:
        args.append(f"--defaults-file={defaults}")

    def execute(statement, *, expected_error=False):
        result = subprocess.run(
            [*args, "--batch", "--skip-column-names", "--database=ovalens_hatchery_db"],
            input=statement, text=True, capture_output=True, timeout=15,
        )
        if expected_error:
            assert result.returncode != 0 and "(45000)" in result.stderr, result.stderr
        else:
            assert result.returncode == 0, result.stderr
        return [row.split("\t") for row in result.stdout.splitlines()]

    return execute


def test_distinct_junction_links(course_query):
    for table, parent, child in [
        ("session_operator_assignments", "user_id", "session_id"),
        ("scan_anomaly_detections", "anomaly_type_id", "scan_id"),
        ("batch_order_allocations", "batch_id", "order_id"),
    ]:
        rows = course_query(
            f"SELECT {parent}, COUNT(DISTINCT {child}) FROM {table} "
            f"WHERE {parent} BETWEEN 1 AND 4 GROUP BY {parent} ORDER BY {parent};"
        )
        assert rows == [["1", "15"], ["2", "10"], ["3", "20"], ["4", "18"]]


def test_reports_count_each_entity_once(course_query):
    assert course_query("SELECT total_eggs_set FROM vw_breeder_farm_quality_benchmark "
                        "WHERE farm_code='FARM-BYW-01';") == [["3020"]]
    staff = course_query("CALL sp_get_user_registration_and_audit_summary('2026-05-01','2026-07-31','');")
    assert next(row[:4] for row in staff if row[0] == "ADMIN") == ["ADMIN", "2", "2", "10"]
    # A completed batch gains another session. The extra session contributes no hatchlings.
    report = course_query("""
        START TRANSACTION;
        INSERT INTO candling_sessions(session_code,batch_id,device_id,started_at)
        VALUES ('TEST-SECOND-RUN',1,1,'2026-06-11 09:00:00');
        CALL sp_get_economic_penoy_energy_roi('KAYUMANGGI',12.50);
        ROLLBACK;
    """)
    assert report[0][3:6] == ["2", "2070", "28.00"]


def test_live_session_totals(course_query):
    rows = course_query("""
        START TRANSACTION;
        DELETE FROM egg_scans WHERE scan_id=1;
        UPDATE egg_scans SET inference_ms=41 WHERE scan_id=2;
        SELECT total_scanned,avg_inference_ms FROM vw_session_scan_totals WHERE session_id=1;
        ROLLBACK;
        SELECT total_scanned,avg_inference_ms FROM vw_session_scan_totals WHERE session_id=1;
    """)
    assert rows == [["1", "41.00"], ["2", "27.00"]]


def test_threshold_and_review_without_markers(course_query):
    rows = course_query("""
        START TRANSACTION;
        UPDATE edge_devices SET sort_confidence=0.85 WHERE device_id=1;
        INSERT INTO egg_scans(scan_uuid,session_id,sequence_number,cradle_index,final_class,
                              confidence,inference_ms,routing_action,scanned_at)
        VALUES (UUID(),1,99,99,'FERTILE',0.80,28,'ACCEPT','2026-06-11 08:08:00');
        SELECT routing_action,detected_marker_count FROM vw_manual_review_anomaly_queue
        WHERE scan_id=LAST_INSERT_ID();
        ROLLBACK;
    """)
    assert rows == [["MANUAL_REVIEW", "0"]]


@pytest.mark.parametrize("statement", [
    "INSERT INTO users(employee_code,email,password_hash,full_name) VALUES ('TEST','invalid','demo','Tester')",
    "UPDATE batches SET hatched_count=9999 WHERE batch_id=13",
    "DELETE FROM batches WHERE batch_id=1",
    "INSERT INTO candling_sessions(session_code,batch_id,device_id,started_at) "
    "VALUES ('TEST-DAY-9',1,1,'2026-06-10 08:00:00')",
])
def test_integrity_guards(course_query, statement):
    course_query(f"START TRANSACTION; {statement}; ROLLBACK;", expected_error=True)
