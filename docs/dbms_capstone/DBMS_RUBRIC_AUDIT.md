# Verification results for the DBMS course submission

The installation and demonstration scripts were executed in a fresh XAMPP MariaDB 10.4.32 instance. The schema uses InnoDB, UTF-8, strict data validation and `ONLY_FULL_GROUP_BY`. The results below use the supplied seed data.

| Assignment requirement | Observed result |
| --- | --- |
| Relational design | 15 tables and 17 foreign keys. Unique business identifiers, composite junction keys, numeric range checks and explicit deletion rules are in the [DDL](ovalens_dbms_complete_mysql.sql). |
| ERD | The [relationship map and attribute catalog](../diagrams/database_erds/ovalens_dbms_erd.pdf) cover all 15 tables. Four references to staff permit an absent user. |
| Parent tables, 5–50 each | Users 12, breeds 7, farms 8, incubators 10, devices 6, anomaly types 8 and buyers 10. |
| Child tables, 20–30 each | Batches 24, sessions 25, scans 30, orders 22 and audit logs 25. Three audit entries come from actual override updates during installation. |
| Many-to-many relationships | Operator assignments 81, marker detections 79 and order allocations 75. In each table, parents 1, 2, 3 and 4 link to exactly 15, 10, 20 and 18 distinct related entities respectively. |
| At least five conditional views with 3–5 tables | Seven views cover session totals, batch yields, the review queue, operator workload, farm performance, monthly sales and station latency. Each uses 3–5 underlying tables and a filter or grouping clause. |
| Five to ten parameterized aggregate procedures | Eight procedures execute with date, keyword, status, confidence, cost or other input filters. The [reference](README_STUDY_GUIDE.md) lists the arguments and aggregates. |
| Five to ten triggers | Seven integrity and audit triggers cover insert, update and delete events. |
| Object documentation | Complete column-level data dictionary and specifications for all 15 tables, 7 views, 8 procedures and 7 triggers are in the [object documentation](DATABASE_OBJECT_DOCUMENTATION.md) and [study guide](README_STUDY_GUIDE.md). |

## Results to reproduce

Run the [demo queries](06_verification_and_demo_queries.sql) after installation.

| Check | Expected output | What it establishes |
| --- | --- | --- |
| Checkpoint distribution | Day 10, 25 sessions | Each seeded session occurs ten calendar days after its batch was set. |
| Farm reconciliation | Zero differences, Bayawan has 3,020 eggs | Multiple sessions on a batch preserve the farm total. |
| Registration and audit report, May–July 2026 | ADMIN has 2 registered, 2 active and 10 audit events | Staff counts count people once across multiple events. |
| Economic report at PHP 12.50/kWh | IP-Kayumanggi has 2,070 hatchlings and 2 confirmed Penoy eggs, valued at PHP 28 in salvage | Each batch contributes hatchlings once and each rejected scan contributes once. |
| Review queue after the three overrides | Scan IDs 20 and 30 | Resolved scans leave the work queue. |
| Transactional deletion from session 1 | 1 scan after deletion, 2 after rollback | Counts reflect underlying scans without stale summary records. |
| Guard tests | Invalid email, hatch overflow, protected batch deletion and a Day-9 session each raise SQLSTATE 45000 | The database rejects each invalid operation. |

The standalone course schema is the grading target. The [production schema reference](OVALENS_CODEBASE_DB_SCHEMA.md) supplies background on the deployed application.

## Repeat the automated checks

The [course regression tests](../../backend/tests/test_dbms_course_submission.py) check the editable ERD and run transactional queries against the seeded course database. All nine cases passed on MariaDB 10.4.32. In PowerShell, set the client path and, if needed, a MariaDB client option file for your test connection.

```powershell
$env:OVALENS_COURSE_MYSQL = 'C:\xampp\mysql\bin\mysql.exe'
# Optional: set OVALENS_COURSE_DEFAULTS to the path of your local client option file.
python -m pytest backend/tests/test_dbms_course_submission.py -q
```
