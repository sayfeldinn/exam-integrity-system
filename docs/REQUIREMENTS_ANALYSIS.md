# Requirements Analysis & Specification (SRS)
## AI-Based Online Exam Integrity System

> **Project:** Graduation Project — Faculty of Computers and Data Science, Alexandria University  
> **Team:** 8 Members (Lead: Seif Eldeen Nasser)  
> **Repository:** `sayfeldinn/exam-integrity-system`  
> **Document Version:** 1.0.0  
> **Status:** Approved / Baselined for Milestone Planning  

---

## 1. Executive Summary & Purpose

The **AI-Based Online Exam Integrity System** (branded in design prototype as **ExamGuard AI**) is an automated, real-time proctoring and exam integrity assurance platform designed for remote examinations. The system leverages multi-modal AI/computer vision, audio signal analysis, and client-side browser telemetry to continuously monitor examinees during an exam session, assess potential cheating behaviors, synthesize a dynamic risk score, and equip proctors with real-time alerting, session monitoring, and post-exam audit reports.

---

## 2. Project Scope & Strategy

### 2.1 Web-First Scope
- **Student Exam Client:** Strictly browser-based desktop/laptop application built on **React 18 + Vite 6** (original spec said Next.js; switched during M0 — see `docs/PROJECT_CONTEXT.md` §9). Mobile exam-taking is deliberately omitted because core integrity controls (browser lockdown, tab switching detection, multi-window events, Alt+Tab monitoring, and dual-peripheral streaming) are strictly bound to desktop/laptop environments.
- **Proctor Interface:** Web-based operational dashboard. (A mobile companion app in Flutter is designated as a future extension and will consume the identical FastAPI endpoints).

### 2.2 Phased Delivery: MVP vs. Full Vision
The complete roadmap encompasses **20 distinct features** divided across 6 functional pillars. The current graduation project deliverable targets a verified 5-pillar MVP before graduating auxiliary features:

```mermaid
graph TD
    subgraph MVP Core Pillars
        P1[1. Student Enrollment & Identity Base]
        P2[2. Pre-Exam Liveness Verification]
        P3[3. Continuous Identity Re-Verification]
        P4[4. Real-time Suspicious Behavior & Risk Fusion]
        P5[5. Proctor Live Monitoring Dashboard]
    end

    subgraph Extended / Post-MVP Features
        E1[Object & Phone Detection YOLOv8]
        E2[Multi-speaker Audio Diarization & Noise]
        E3[Full Session S3 Archival / Video Clips]
        E4[LLM Proctor Assistant Gemini]
        E5[Automated Post-Exam PDF Audit Reports]
        E6[Flutter Proctor Mobile Companion]
    end

    P1 --> P2 --> P3 --> P4 --> P5
    P5 -.-> E1 & E2 & E3 & E4 & E5 & E6
```

---

## 3. User Roles & Stakeholders

| Role / Actor | Description & Primary Objectives | Permissions & Access Scope |
| :--- | :--- | :--- |
| **Student (Examinee)** | Enrolls in the system with student ID and face capture, conducts pre-exam system/hardware/liveness checks, takes the exam under continuous monitoring, and receives warning notifications on infractions. | Restricted to assigned exam sessions, own verification checks, and submission screens. |
| **Proctor (Invigilator)** | Monitors concurrent student streams, receives instant violation alerts with severity tiers, inspects live risk scores, views violation snapshots/frames, and executes proctoring actions. | Access to live session feeds, violation feeds, and incident logs for proctored exams. |
| **Admin (Academic Staff)** | Manages course rosters, exam configurations, student account credentials, identity databases, and system configuration. | Full CRUD permissions across courses, exams, students, and proctor assignments. |

---

## 4. Functional Requirements (FR)

### 4.1 Module 1: Enrollment, Authentication & Identity Verification
- **FR-1.1 Student Identity Registration:** The system shall capture student credentials (Name, University ID, Password) and store a baseline frontal facial image and face embeddings.
- **FR-1.2 Identity Verification:** Prior to exam access, the system shall compare the live webcam face capture against the stored enrollment baseline using face embeddings (FaceNet/ArcFace) with a configurable cosine similarity threshold.
- **FR-1.3 Liveness Detection:** The system shall execute active or passive liveness detection (blink detection, micro-movements, challenge-response head pose) to prevent spoofing via photographs, digital screens, or pre-recorded video feeds.
- **FR-1.4 Continuous Re-verification:** During an active exam session, the system shall periodically re-verify the candidate's face embedding to ensure the registered student has not been substituted.

### 4.2 Module 2: Computer Vision & Presence Monitoring
- **FR-2.1 Face Presence & Face Loss Tracking:** The system shall continuously track the presence of a face in the webcam feed. If no face is detected for more than $T_{\text{loss}}$ seconds (e.g., 5s), a `face_loss` violation must be triggered.
- **FR-2.2 Head Pose Estimation:** The system shall compute pitch, yaw, and roll using facial landmarks (MediaPipe Face Mesh). When the yaw or pitch exceeds threshold boundaries (looking left, right, up, or down excessively), a `head_turn` violation event is generated.
- **FR-2.3 Eye Tracking / Gaze Deviation:** The system shall estimate iris position and gaze direction relative to the screen to flag prolonged gaze deviations away from the display.
- **FR-2.4 Multiple Person Detection:** The system shall monitor the visual frame for additional faces/bodies. Detection of $\ge 2$ people triggers an immediate `person` violation.
- **FR-2.5 Prohibited Object Detection (YOLOv8):** The vision pipeline shall infer presence of prohibited items (specifically smartphones/mobile phones, paper sheets, secondary screens) and trigger a `phone` violation with bounding boxes and frame snapshots.

### 4.3 Module 3: Audio & Environmental Analysis
- **FR-3.1 Voice Activity Detection (VAD):** The audio service shall ingest audio via WebRTC streams and distinguish human speech from ambient room noise using VAD.
- **FR-3.2 Multi-Speaker & Whisper Detection:** The system shall detect multiple voices speaking in the room or sustained whispering during the examination.
- **FR-3.3 Ambient Noise Level Threshold:** The system shall compute continuous audio energy/decibel levels, triggering a `noise` violation if background disturbance crosses baseline thresholds.

### 4.4 Module 4: Screen & System Telemetry
- **FR-4.1 Tab Switching & Window Focus Loss:** The client application shall detect when the exam tab loses focus (`visibilitychange`, `window.onblur`) and emit a `screen_leave` violation.
- **FR-4.2 Keystroke & Clipboard Interception:** The client application shall detect and log attempts to perform copy (`Ctrl+C`), paste (`Ctrl+V`), and key chords like `Alt+Tab`.
- **FR-4.3 Screenshot / Screen Capture Interception:** The client application shall detect screen-capture shortcut key events or print-screen inputs where browser security policies permit.

### 4.5 Module 5: Risk Engine & Suspicious Behavior Fusion
- **FR-5.1 Violation Normalization:** Each detected event must be recorded with a normalized schema containing `session_id`, `type`, `timestamp`, `confidence`, and `risk_contribution` ($[0.0, 1.0]$).
- **FR-5.2 Composite Risk Scoring:** The risk engine shall compute a live cumulative risk score ($0\% - 100\%$) utilizing event weights, recency decay, and frequency dampening:
  - **Normal (Green):** $< 30\%$ (routine minor shifts)
  - **Review Needed (Amber):** $30\% - 70\%$ (repeated head turns, intermittent noise)
  - **High Probability Cheating (Red):** $> 70\%$ (phone detected, multiple people, face absence)
- **FR-5.3 Proctor AI Assistant (Gemini LLM):** The platform shall expose a conversational natural language interface allowing proctors to query session databases (e.g., *"Which students had phone detections in the last 15 minutes?"*).

### 4.6 Module 6: Proctor Dashboard & Reporting
- **FR-6.1 Real-Time Session Monitoring:** The dashboard shall render grid and list views of active exam participants with live status indicators, camera feeds, and risk scores.
- **FR-6.2 Live Alert Dispatch:** High-severity violations shall dispatch immediate WebSocket-driven visual and auditory alerts to the proctor's terminal.
- **FR-6.3 Student Warning Dispatch:** Proctors shall have the ability to send in-exam cautionary messages directly to a student's active exam view.
- **FR-6.4 Incident Audit Report Generation:** Upon session conclusion, the system shall aggregate violation records, risk trends, and evidence snapshots into an exportable PDF Incident Report.

---

## 5. Non-Functional Requirements (NFR)

### 5.1 Performance & Latency
- **NFR-1 (Detection-to-Alert Latency):** Violation events detected on client or inference services must be processed, recorded, and reflected on the Proctor Dashboard within $\le 2.0$ seconds.
- **NFR-2 (Client-Side Overhead):** Lightweight client-side landmarking (MediaPipe/TF.js) must run at $\ge 15\text{ FPS}$ without exceeding $40\%$ CPU utilization on typical dual-core student laptops.
- **NFR-3 (API Response Time):** Core REST endpoints (such as `GET /api/v1/health` and session metadata retrievals) must respond with $p95 < 100\text{ms}$.

### 5.2 Scalability & Resource Allocation
- **NFR-4 (Concurrent Sessions):** The API and WebSocket gateway architecture must support at least 100 concurrent active student streams per proctor cluster without socket drops.
- **NFR-5 (Decoupled Microservice Compute):** Heavy ML inference (YOLO, deep face embeddings, audio processing) must run as decoupled worker services to prevent blocking the primary FastAPI async event loop.

### 5.3 Security, Privacy & Integrity
- **NFR-6 (Authentication & Token Security):** All non-health endpoints must require JSON Web Tokens (JWT) using secure signing (`HS256`/`RS256`), with strict role-based access control (`student`, `proctor`, `admin`).
- **NFR-7 (Cryptographic Storage):** Passwords must be hashed using `bcrypt`. Biometric facial embeddings must be encrypted at rest and never stored as raw unhashed biometric dumps if exportable.
- **NFR-8 (Data Integrity & Foreign Constraints):** All violation logs must link immutably via UUID foreign keys to existing sessions and students in PostgreSQL with cascade protection.

### 5.4 Usability & UI/UX Standards
- **NFR-9 (Design Consistency):** Implement dark slate UI design tokens matching Figma specification (Background `#0F172A`, Surface `#1E293B`, Accent Teal `#23D2CD`, Typography: Inter).
- **NFR-10 (Failure Transparency):** If network loss occurs between student and backend, client-side caching must buffer violations and display clear fallback messaging (`API unreachable — attempting reconnect`).

---

## 6. System Architecture & Component Mapping

```
                                 ┌──────────────────────────────────────────────┐
                                 │                CLIENT LAYER                  │
                                 │   Next.js 14+ (App Router) [apps/web]        │
                                 │  - Student Exam Client (Webcam, Mic, Screen) │
                                 │  - Proctor Real-time Dashboard               │
                                 └──────────────┬───────────────────────────────┘
                                                │ WebRTC / REST / WebSockets
                                                ▼
┌───────────────────────────────────────────────────────────────────────────────────────────────┐
│                                       BACKEND CORE                                            │
│                                                                                               │
│    ┌─────────────────────────┐               ┌───────────────────────────────────────────┐    │
│    │  FastAPI Gateway        │──────────────►│               PostgreSQL 16               │    │
│    │  (services/api)         │               │  Tables: students, sessions, violations   │    │
│    │  - Auth & RBAC (JWT)    │               └───────────────────────────────────────────┘    │
│    │  - Session Management   │                                     ▲                          │
│    │  - WebSocket Hub        │◄─────────────┐                      │                          │
│    └────────────┬────────────┘              │                      │                          │
│                 │                           │                      │                          │
│                 ▼                           │                      │                          │
│    ┌─────────────────────────┐              │                      │                          │
│    │   Redis (Cache & PubSub)│──────────────┘                      │                          │
│    └────────────┬────────────┘                                     │                          │
│                 │                                                  │                          │
│                 ▼                                                  │                          │
│   ┌───────────────────────────┐                                    │                          │
│   │    ML / INFERENCE POOL    │────────────────────────────────────┘                          │
│   │  - services/cv-identity   │  (FaceNet / ArcFace / MediaPipe: Liveness, Re-verification)   │
│   │  - services/cv-objects    │  (YOLOv8: Phone & multi-person detection)                     │
│   │  - services/audio         │  (WebRTC VAD / pyannote / librosa: Noise & multi-speaker)     │
│   │  - services/risk-engine   │  (Heuristic / CNN risk scorer + Gemini Assistant)             │
│   └───────────────────────────┘                                                               │
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 7. Data Models & API Contracts

### 7.1 Database Schema (v0 migrated via Alembic)

> **Implementation note (2026-12-30):** the schema below is the original M0
> v0 design (`students`/`sessions`/`violations`). It was superseded during M0
> by `docs/database_design.md` v0.1 (24-entity design, 22 tables migrated in
> `services/api`, head `e8b3f0c7a164`) and `docs/API_CONTRACT.md` v0.2.0.

```mermaid
erDiagram
    STUDENT ||--o{ SESSION : "participates in"
    SESSION ||--o{ VIOLATION : "logs"

    STUDENT {
        uuid id PK
        string name
        string university_id UK
        string registered_photo_ref
        string hashed_password
        enum role "student | proctor | admin"
        timestamp created_at
    }

    SESSION {
        uuid id PK
        uuid student_id FK
        string exam_id
        timestamp start_time
        enum status "pending | active | ended"
        timestamp created_at
    }

    VIOLATION {
        uuid id PK
        uuid session_id FK
        enum type "phone | person | face_loss | head_turn | voice | noise | screen_leave"
        timestamp timestamp
        float risk_contribution "0.0 to 1.0"
        float confidence "0.0 to 1.0"
        jsonb meta
    }
```

### 7.2 Violation Enums & Metadata Schema

| Violation Type | Severity Weight | Typical Metadata (`meta` JSONB) |
| :--- | :--- | :--- |
| `phone` | **0.85 – 0.95** | `{"bbox": [x1, y1, x2, y2], "frame_url": "..."}` |
| `person` | **0.80 – 0.90** | `{"person_count": 2, "frame_url": "..."}` |
| `face_loss` | **0.60 – 0.75** | `{"duration_seconds": 8}` |
| `head_turn` | **0.40 – 0.60** | `{"direction": "left", "yaw_angle": 34.2, "count": 4}` |
| `voice` | **0.50 – 0.70** | `{"speaker_count": 2, "decibel_level": 68}` |
| `noise` | **0.20 – 0.40** | `{"ambient_db": 75, "threshold": 60}` |
| `screen_leave` | **0.50 – 0.70** | `{"event": "tab_switch", "duration_seconds": 3}` |

---

## 8. Milestone Traceability Matrix

| Milestone | Target Horizon | Core Requirements Addressed | Verifiable Deliverables |
| :--- | :--- | :--- | :--- |
| **M0: Foundation & Scaffolding** | Weeks 1–2 | Base infrastructure, Docker, CI/CD, DB migrations, API health contract | - Monorepo skeleton & Ruleset<br>- `services/api` + Alembic migration<br>- `infra/docker-compose.yml`<br>- `packages/shared` types |
| **M1: Student Enrollment** | Weeks 3–4 | FR-1.1, FR-1.2, NFR-6, NFR-7 | - Student registration UI<br>- ID & baseline face capture<br>- DB schema storage with face embeddings |
| **M2: Liveness Detection** | Weeks 5–6 | FR-1.3, NFR-1, NFR-2 | - Real-time blink / landmark liveness<br>- End-to-end integration (`web` $\rightarrow$ `cv-identity` $\rightarrow$ `api`) |
| **M3: Continuous Re-verification** | Weeks 7–8 | FR-1.4, FR-2.1 | - In-exam continuous verification loops<br>- Real-time face presence tracking & dropout alerts |
| **M4: Suspicious Behavior & Risk** | Weeks 9–10 | FR-2.2, FR-2.4, FR-4.1, FR-5.1, FR-5.2 | - Head pose estimation<br>- Multi-person detection<br>- Tab switch monitoring<br>- Composite live risk engine calculation |
| **M5: Proctor Dashboard** | Weeks 11–12 | FR-6.1, FR-6.2, FR-6.3, NFR-4 | - Live multi-student grid view<br>- Instant violation alert stream<br>- Risk score visualization and warning dispatch |
| **M6: Integration & Defense Prep** | Weeks 13+ | System verification, NFR-1 to NFR-10, Audit Reports | - End-to-end integration stress tests<br>- PDF Incident report export<br>- Defense rehearsal & live demonstration |
