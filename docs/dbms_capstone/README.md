# OvaLens capstone database implementation

**Foundation University · Database Management Systems**

OvaLens records where duck eggs came from, which incubator held each batch, what the Day-10 candling station observed, and how much of the harvest went to each buyer. This branch contains a standalone course implementation in **MariaDB 10.4.32 (XAMPP)**. The live OvaLens application uses PostgreSQL 16.

## Submission files

| File | What to review |
| --- | --- |
| [Defense presentation (HTML slides)](presentation.html) · [PDF export](OvaLens_DBMS_Presentation.pdf) · [PowerPoint (.pptx)](OvaLens_DBMS_Presentation.pptx) | 16-slide minimalist presentation covering the 10 rubric criteria, DDL types, interactive Crow's Foot ERD, 7 views, 8 stored procedures, 7 triggers, and live defense runbook with speaker notes. |
| [Installation and seed SQL](ovalens_dbms_complete_mysql.sql) | Creates the database, keys and constraints, loads the June–August 2026 teaching dataset, and installs all views, procedures and triggers. |
| [Database object documentation](DATABASE_OBJECT_DOCUMENTATION.md) | Complete data dictionary for all 15 tables (columns, types, defaults, constraints, FKs), 7 views, 8 stored procedures and 7 triggers. |
| [Entity-relationship diagram (PDF)](../diagrams/database_erds/ovalens_dbms_erd.pdf) | Printable relationship map and attribute catalog, including optional foreign keys and composite keys. |
| [Editable ERD](../diagrams/database_erds/ovalens_dbms_3nf.dbml) | Table definitions, keys and foreign-key references in DBML. |
| [Database design and object reference](README_STUDY_GUIDE.md) | Normalization decisions, table purposes, view joins, procedure arguments, trigger events and worked queries. |
| [Verification and demonstration SQL](06_verification_and_demo_queries.sql) | Counts every table, demonstrates each junction, reads every view, calls every procedure and exercises the integrity rules. |
| [Rubric and verified results](DBMS_RUBRIC_AUDIT.md) | Expected results and how to reproduce them. |

## Run the submission

1. Start the MariaDB server in XAMPP and open a MariaDB client with permission to create a database and its objects. Use a fresh instance where `ovalens_hatchery_db` does not exist. The installer creates that name and has no database deletion step.
2. From the repository root, open the command-line client with `C:\xampp\mysql\bin\mysql.exe --abort-source-on-error -u root -p`. Substitute the local database account as needed.
3. Run these commands **inside the client**, in order. The first file uses client-side `DELIMITER` directives for stored programs. Stop on any installation error before running the verification file.

    ```sql
    SOURCE docs/dbms_capstone/ovalens_dbms_complete_mysql.sql
    SOURCE docs/dbms_capstone/06_verification_and_demo_queries.sql
    ```

4. Compare the returned rows with the [verified results](DBMS_RUBRIC_AUDIT.md). The scan deletion in the demonstration is rolled back. Run the commented negative tests individually to see each expected database error.

## Reading the data

A batch identifies the breed, supplier and incubator. Each session belongs to one batch and one station. An egg scan belongs to one session. Its biological result is `FERTILE` or `INFERTILE`. Its sorting decision is `ACCEPT`, `REJECT` or `MANUAL_REVIEW`. Only confirmed rejects contribute to the estimated Penoy salvage at PHP 14 per egg. Pending reviews remain visible even when there are no marker detections.

The breed catalog includes seven entries so the hatchery can maintain reference data. All 24 teaching batches and all 25 candling sessions use IP-Itim, IP-Khaki or IP-Kayumanggi. Session registration checks the target breed and Day-10 checkpoint. The automatic scan insertion trigger reads the station's saved confidence threshold. The default and minimum are 0.70. Manual diagnostic scanning is an application workflow outside this dataset.

The 30 scan records are an inspection sample. Batch hatch totals and order quantities describe full lots. The economic procedure values the sampled rejects and recorded hatchlings at catalog rates. For booked sales, the sales view uses agreed allocation prices on approved or released orders. These figures answer different questions.

## Demonstration example

To trace Bayawan's egg supply, open `vw_breeder_farm_quality_benchmark` for `FARM-BYW-01`. The farm supplied **3,020 eggs**. Its batches can have multiple sessions, so the view totals the sessions per batch before summing the farm's eggs. To trace staff participation, group `session_operator_assignments` by operator. The first four operators worked **15, 10, 20 and 18 distinct sessions**.
