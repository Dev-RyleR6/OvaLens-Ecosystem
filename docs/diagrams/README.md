# OvaLens System Diagrams & Architectural Schematics

This directory contains architectural blueprints, hardware wiring schematics, operational flowcharts, and database Entity-Relationship Diagrams (ERDs) for the **OvaLens** Capstone manuscript and defense presentation.

---

## 📁 Diagram Subdirectories

* [`architecture/`](file:///d:/Ryle_Gabotero/side_projects/Capstone/docs/diagrams/architecture): High-level monorepo topology, Input-Process-Output (IPO) framework, and DSRM research methodology.
* [`architecture/`](file:///d:/Ryle_Gabotero/side_projects/Capstone/docs/diagrams/architecture): High-level conceptual frameworks, Input-Process-Output (IPO) matrix, and DSRM research methodology.
* [`flowcharts/`](file:///d:/Ryle_Gabotero/side_projects/Capstone/docs/diagrams/flowcharts): System activity flowchart, candling inference flow, and diverter kinematics state machines.
* [`hardware_schematics/`](file:///d:/Ryle_Gabotero/side_projects/Capstone/docs/diagrams/hardware_schematics): ESP32 pinouts, relay connections, power rails, and optical beam-break sensor debouncing.
* [`database_erds/`](file:///d:/Ryle_Gabotero/side_projects/Capstone/docs/diagrams/database_erds): PostgreSQL 16 relational database schema and SQLite WAL edge data models.
* [`database_erds/`](file:///d:/Ryle_Gabotero/side_projects/Capstone/docs/diagrams/database_erds/README.md): PostgreSQL 16 master relational schema and SQLite WAL edge data models.
* [`use_cases/`](file:///d:/Ryle_Gabotero/side_projects/Capstone/docs/diagrams/use_cases): UML Use Case diagrams, actor permissions, and operational scopes.

### 📊 Master Diagram Matrix

| Subsystem / Purpose | Editable Model (`.drawio`) | Interactive Browser View (`.html`) | Category |
| Subsystem / Purpose | Source / Editable View | Interactive Browser View | Category |
| :--- | :--- | :--- | :--- |
| **Database ERDs (PostgreSQL + SQLite WAL)** | [`database_erds/README.md`](file:///d:/Ryle_Gabotero/side_projects/Capstone/docs/diagrams/database_erds/README.md) | Mermaid `erDiagram` in README | Data Architecture |
| **Input-Process-Output (IPO) Matrix** | [`IPO_Academic_Final.drawio`](file:///d:/Ryle_Gabotero/side_projects/Capstone/docs/diagrams/architecture/IPO_Academic_Final.drawio) | [`IPO_Academic_Final.drawio.html`](file:///d:/Ryle_Gabotero/side_projects/Capstone/docs/diagrams/architecture/IPO_Academic_Final.drawio.html) | Conceptual Framework |
| **Research Methodology (DSRM + Agile)** | [`Methodology_Updated.drawio`](file:///d:/Ryle_Gabotero/side_projects/Capstone/docs/diagrams/architecture/Methodology_Updated.drawio) | [`Methodology_Updated.drawio.html`](file:///d:/Ryle_Gabotero/side_projects/Capstone/docs/diagrams/architecture/Methodology_Updated.drawio.html) | Methodology Architecture |
| **System Activity & Candling Flowchart** | [`Systemflow_chart_final.drawio`](file:///d:/Ryle_Gabotero/side_projects/Capstone/docs/diagrams/flowcharts/Systemflow_chart_final.drawio) | [`Systemflow_chart_final.drawio.html`](file:///d:/Ryle_Gabotero/side_projects/Capstone/docs/diagrams/flowcharts/Systemflow_chart_final.drawio.html) | Operational Logic |
| **Master UML Use Case Diagram** | [`OvaLens_Use_Case_Diagram.drawio`](file:///d:/Ryle_Gabotero/side_projects/Capstone/docs/diagrams/use_cases/OvaLens_Use_Case_Diagram.drawio) | [`OvaLens_Use_Case_Diagram.drawio.html`](file:///d:/Ryle_Gabotero/side_projects/Capstone/docs/diagrams/use_cases/OvaLens_Use_Case_Diagram.drawio.html) | Role & Permissions |

---

## 🏛️ 1. High-Level System Architecture Diagram

```mermaid
graph TD
    subgraph Physical_Conveyor["Physical Candling Sorter (Conveyor Lane 1)"]
        Egg["Duck Egg on Roller"]
        Strobe["High-Intensity Candling LED (GPIO 19)"]
        OptSensor["Optical Beam-Break Sensor (GPIO 14)"]
        ESP32["ESP32 IoT Microcontroller"]
        Servo["Pneumatic Diverter Flipper (GPIO 18)"]
        Cam["High-Speed Industrial Camera"]
    subgraph Physical_Conveyor["1. Physical Candling Sorter (Unified ESP32 Rig - unified_v4)"]
        Egg["Day-10 Duck Egg on Conveyor"]
        OptSensor["Optical IR Sensor (GPIO 26 - Active LOW)"]
        Stepper["NEMA Stepper Motor + A4988 (STEP 16 / DIR 4 / EN 17)"]
        Strobe["Candling Lamp LED Relay (GPIO 27)"]
        ESP32["Unified ESP32 Controller (115200 baud UART)"]
        Servo["Diverter Gate Servo (GPIO 32 PWM)"]
        Cam["Candling Camera (DirectShow / V4L2)"]

        Egg -->|Breaks Beam| OptSensor
        OptSensor -->|Hardware Interrupt 600ms| ESP32
        ESP32 -->|Strobe Pulse| Strobe
        Egg -->|40ms confirm / 350ms clear| OptSensor
        OptSensor -->|Auto softwarePause| ESP32
        ESP32 -->|Step-position control| Stepper
        ESP32 -->|LIGHT_ON / Auto-off 15s| Strobe
        Strobe -->|Transillumination| Egg
        Egg -->|Photons| Cam
        ESP32 -->|Delta-t Actuation Delay| Servo
        Egg -->|Live Frame| Cam
        ESP32 -->|ADVANCE_REJECT / SORT| Servo
    end

    subgraph Edge_Node["Edge Computing Station (Raspberry Pi 5 / PC)"]
        Cam -->|DirectShow / V4L2 Frames| FrameGrabber["Thread 1: Frame Grabber"]
        FrameGrabber -->|Frame Queue| InferEngine["Thread 2: YOLOv8 ONNX FP16 Engine"]
        InferEngine -->|Accept / Reject Action| SerialWorker["Thread 3: ESP32 PySerial Worker"]
        SerialWorker -->|UART Command 115200| ESP32
        InferEngine -->|Scan DTO| LocalStore["Thread 4: SQLite WAL Local Store"]
        LocalStore -->|Async Batch Queue| SyncWorker["Sync Worker: Background HTTP REST"]
        InferEngine -->|GUI Stream| CTkUI["Main Thread: CustomTkinter 60 FPS UI"]
    subgraph Edge_Node["2. Edge Computing Station (edge/ - PC or Raspberry Pi 5)"]
        Cam -->|Drain buffer & capture| FrameGrabber["Thread 1: CameraGrabber"]
        FrameGrabber -->|Frame + Heuristics| InferEngine["Thread 2: YOLOv8 ONNX Engine"]
        InferEngine -->|Position-based cycle| SerialWorker["Thread 3: ThreeBoardCycle + BoardLink"]
        SerialWorker -->|PING / ARM / ADVANCE_REJECT| ESP32
        InferEngine -->|Immediate durable write| LocalStore[("Thread 4: SQLite WAL (local_scans.db)")]
        LocalStore -->|Metadata & image outbox| SyncWorker["BackgroundSyncWorker"]
        InferEngine -->|60 FPS preview & review| CTkUI["Main Thread: CustomTkinter Operator UI"]
        LocalStore --> EdgeTelemetry["EdgeTelemetryServer (:8099)"]
    end

    subgraph Cloud_Server["Central Hatchery Server (FastAPI + PostgreSQL 16)"]
        SyncWorker -->|POST /api/v1/scans/batch| FastAPIServer["FastAPI Backend Engine"]
    subgraph Cloud_Server["3. Central Hatchery Server (backend/ - FastAPI + PostgreSQL 16)"]
        SyncWorker -->|HTTPS/HTTP REST + X-API-Key| FastAPIServer["FastAPI Backend (:8000)"]
        FastAPIServer -->|SQLAlchemy 2.0 ORM| PostgresDB[("PostgreSQL 16 Database")]
        FastAPIServer -->|PDF/CSV Reports| ReportEngine["Report Generator Service"]
        FastAPIServer -->|Analytics & Penoy Yield| ReportEngine["CSV / PDF Report & Notification Services"]
    end

    subgraph Admin_Client["Hatchery Management Portal (React 18 + Vite)"]
        FastAPIServer -->|JSON REST API| ReactDashboard["Web Dashboard (Port 3000)"]
        ReactDashboard -->|Incubation Tray Matrix| OperatorView["Operator & Manager Devices"]
    subgraph Admin_Client["4. Admin Web Portal (dashboard/ - React 18 + Vite + TypeScript)"]
        FastAPIServer -->|JWT REST API| ReactDashboard["Hatchery Dashboard"]
        ReactDashboard -->|Overview, Batches, Scans, Users, Devices| OperatorView["Admin / Manager / Operator Browsers"]
    end

    classDef primary fill:#800000,stroke:#5C0000,stroke-width:2px,color:#fff;
    classDef edge fill:#1E293B,stroke:#334155,stroke-width:2px,color:#38BDF8;
    classDef success fill:#15803D,stroke:#166534,stroke-width:2px,color:#fff;
    class FastAPIServer,ReactDashboard primary;
    class InferEngine,SyncWorker edge;
    class InferEngine,SyncWorker,SerialWorker edge;
    class PostgresDB,LocalStore success;
```

> **Note on Hardware Profiles**: OvaLens defaults new stations to `unified_v4` (`firmware/unified_ovalens/unified_ovalens.ino`), consolidating stepper, IR sensor, servo gate, and candling lamp onto one ESP32. Saved `three_v3` (3-board handoff) and `dual_v2` profiles remain supported in [`edge/src/core/settings.py`](file:///d:/Ryle_Gabotero/side_projects/Capstone/edge/src/core/settings.py).

---

## ⚙️ 2. Edge Multi-Threading & Synchronization Flowchart
## ⚙️ 2. Edge Position-Synchronized Sorting & Sync Sequence

```mermaid
sequenceDiagram
    autonumber
    participant Sensor as Optical Sensor (GPIO 14)
    participant ESP as ESP32 Microcontroller
    participant Camera as Camera / Frame Grabber
    participant ONNX as YOLOv8 ONNX FP16
    participant DB as SQLite WAL
    participant Backend as FastAPI Server
    participant Sensor as Optical IR Sensor (GPIO 26)
    participant ESP as Unified ESP32 Firmware
    participant Cycle as Edge Controller (ThreeBoardCycle)
    participant ONNX as YOLOv8 ONNX + Heuristics
    participant DB as SQLite WAL (local_scans.db)
    participant Backend as FastAPI + PostgreSQL 16

    Sensor->>ESP: Optical Beam Break Trigger
    ESP->>Camera: Trigger Pulse & Frame Capture
    Camera->>ONNX: Feed BGR Frame (640x640)
    Note over ONNX: Inference Time = 24.6 ms
    ONNX->>ESP: UART Command ('A'=Accept, 'R'=Reject)
    Note over ESP: Wait Delta-t = D / v (2,000 ms)
    ESP->>ESP: Actuate Pneumatic Servo (250 ms Pulse)
    ONNX->>DB: INSERT INTO local_scans (WAL Mode)
    Note over DB: Immediate write (<1 ms)
    DB-->>Backend: Background HTTP Sync (Every 5s or 50 scans)
    Backend-->>DB: ACK 200 OK (Mark Synced)
    Cycle->>ESP: ARM + RESUME (Conveyor Advances)
    Sensor->>ESP: Egg breaks IR beam (LOW 40ms)
    ESP->>ESP: Engage softwarePause & emit EVENT:EGG_DETECTED
    Cycle->>ESP: LIGHT_ON (GPIO 27)
    Cycle->>ONNX: Flush frames & infer FERTILE / INFERTILE
    Cycle->>DB: INSERT local_scans (is_synced=0, WAL < 1ms)
    Cycle->>ESP: LIGHT_OFF
    alt FERTILE (conf >= sort_confidence)
        Cycle->>ESP: SORT:FERTILE (Gate held neutral)
    else INFERTILE (conf >= sort_confidence)
        Cycle->>ESP: ADVANCE_REJECT (Step-triggered servo sweep at gate)
    else Low confidence / Review error
        Cycle->>Cycle: Hold conveyor until operator MANUAL_REVIEW choice
    end
    Cycle->>ESP: CLEAR_EGG + RESUME (Next search step)
    DB-->>Backend: BackgroundSyncWorker POST /api/v1/scans/sync + images
    Backend-->>DB: 200 OK (ON CONFLICT DO NOTHING -> is_synced=1)
```
