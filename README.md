<p align="center">
  <img src="docs/images/banner.png" alt="WriteWisely Banner" width="100%" />
</p>

<h1 align="center">WriteWisely — Placement Writing Lab & AI Writing Coach</h1>

<p align="center">
  <strong>Workplace writing, measured with precision.</strong>
</p>

<p align="center">
  <a href="#ui-showcase"><img src="https://img.shields.io/badge/UI-Monochrome%20SaaS%20(Dark%20%26%20Light)-18181B?style=for-the-badge" alt="Monochrome SaaS UI" /></a>
  <a href="#tech-stack"><img src="https://img.shields.io/badge/Stack-React%2018%20%2B%20FastAPI-059669?style=for-the-badge" alt="Tech Stack" /></a>
  <a href="#placement-writing-lab"><img src="https://img.shields.io/badge/Placement%20Lab-9%20Workplace%20Briefs-2563EB?style=for-the-badge" alt="Placement Lab" /></a>
  <a href="#30-level-learning-hub"><img src="https://img.shields.io/badge/Curriculum-30%20Levels-7C3AED?style=for-the-badge" alt="30 Levels" /></a>
  <a href="https://github.com/mujju-212/WriteWisely"><img src="https://img.shields.io/github/stars/mujju-212/WriteWisely?style=for-the-badge&color=F59E0B" alt="Stars" /></a>
</p>

<p align="center">
  <em>WriteWisely is a full-stack placement writing assessment and coaching platform built for colleges, training cohorts, and early-career professionals. It pairs a 9-brief Placement Writing Lab (5-axis evidence rubric, originality telemetry, Hints-Only revision loops, and Draft 1 → Revision 2 diffs) with a 30-level adaptive grammar curriculum, an RBAC-protected Instructor Cohort Console, DPDP-compliant privacy controls, and a responsive Dark/Light monochrome SaaS interface.</em>
</p>

## Table of Contents

- [UI Showcase](#ui-showcase)
- [2-Loop Placement Writing Workflow](#2-loop-placement-writing-workflow)
- [Core Capabilities](#core-capabilities)
- [System Architecture](#system-architecture)
- [Tech Stack](#tech-stack)
- [Repository Layout](#repository-layout)
- [Quick Start](#quick-start)
- [Environment Configuration](#environment-configuration)
- [API Reference](#api-reference)
- [Testing & Developer Utilities](#testing--developer-utilities)
- [Troubleshooting](#troubleshooting)
- [Security & DPDP Compliance](#security--dpdp-compliance)
- [Contributors](#contributors)
- [License](#license)

## UI Showcase

### Desktop Experience (`1440×960` — Dark & Light Modes)

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/ui_desktop_dark_overview.png" alt="Desktop Dark Mode — Learner Overview Dashboard" width="100%" />
      <br /><sub><b>Learner Overview (Dark Mode)</b> — Honest empty states, adaptive drill cards & live XP sync</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/ui_desktop_light_writing_lab.png" alt="Desktop Light Mode — Placement Writing Lab" width="100%" />
      <br /><sub><b>Placement Writing Lab (Light Mode)</b> — 9 workplace briefs across Unaided & Hints-Only tracks</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/ui_desktop_dark_instructor.png" alt="Desktop Dark Mode — Instructor Cohort Console" width="100%" />
      <br /><sub><b>Instructor Cohort Console (Dark Mode)</b> — 2×3 telemetry KPIs, Bulk Roster Import, Quiet Nudge & Outcome PDF</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/ui_desktop_dark_chatai.png" alt="Desktop Dark Mode — AI Chat Coach" width="100%" />
      <br /><sub><b>AI Chat Coach (Dark Mode)</b> — Context-aware writing mentor with document uploads & multi-thread history</sub>
    </td>
  </tr>
</table>

### Mobile Responsive Experience (`390×844` — Dark & Light Modes)

<table>
  <tr>
    <td align="center" width="33%">
      <img src="docs/images/ui_mobile_dark_login.png" alt="Mobile Dark Mode — Login & Setup Code Flow" width="100%" />
      <br /><sub><b>Mobile Login (Dark Mode)</b> — Setup-code entry & OTP recovery</sub>
    </td>
    <td align="center" width="33%">
      <img src="docs/images/ui_mobile_dark_overview.png" alt="Mobile Dark Mode — Overview Dashboard" width="100%" />
      <br /><sub><b>Mobile Overview (Dark Mode)</b> — Stacked greeting, 1-col KPIs & slide-out drawer</sub>
    </td>
    <td align="center" width="33%">
      <img src="docs/images/ui_mobile_light_overview.png" alt="Mobile Light Mode — Overview Dashboard" width="100%" />
      <br /><sub><b>Mobile Overview (Light Mode)</b> — Unified monochrome parity with zero horizontal overflow</sub>
    </td>
  </tr>
</table>

## 2-Loop Placement Writing Workflow

<p align="center">
  <img src="docs/images/workflow_2loop.png" alt="WriteWisely 2-Loop Placement Writing Workflow" width="100%" />
</p>

Instead of generating essays for students, WriteWisely measures authentic workplace writing growth across two closed loops:

1. **Unaided Baseline (`PL1_A`)**: Timed 10-minute workplace brief with zero AI hints, originality telemetry (paste ratio, keystroke cadence, tab-blur tracking), and a recruiter readiness checklist.
2. **5-Axis Evidence Rubric**: Automated scoring across **Purpose, Accuracy, Clarity, Tone, and Next Action** with click-to-pin evidence quotes—and graceful fallback to **Unscored — Queued for Instructor Review** whenever an LLM provider is unavailable.
3. **Hints-Only Revision Loop (`PL2`–`PL6`)**: Socratic guiding questions (zero auto-rewrites), side-by-side **Draft 1 → Revision 2** diff inspection, and adaptive **Level 1–30** grammar drills targeted to each learner's recurring error patterns.
4. **Unaided Transfer & Outcomes (`PL7_B`)**: Matched Baseline → Transfer paired uplift calculation, Pseudonymous CSV & External Minimal CSV export for fair evaluation, and downloadable **Outcome PDF** reports for placement officers.

## Core Capabilities

### Placement Writing Lab
- **9 Workplace Briefs (`PL1_A` – `PL7_B`)** covering status updates, client escalations, bug handover notes, meeting follow-ups, and executive summaries.
- **Strict Mode Separation**: Unaided assessment briefs disable live hints; Hints-Only practice briefs guide revisions without giving away full rewrites.
- **Exam Timer, Recruiter Checklist & Diff Viewer**: Built-in 10-minute timer, pre-submission recruiter checklist, and side-by-side Draft 1 → Revision 2 comparison.
- **Originality Telemetry**: Passive keystroke, paste, and tab-focus telemetry surfaced as an **Originality Signal** badge in the Instructor Review modal.

### 30-Level Learning Hub
- **Progressive 30-Level Curriculum** spanning Beginner, Intermediate, and Advanced workplace writing mechanics.
- **Hardened Quizzes & Instant XP Sync**: Server-side answer-key stripping, strict level-unlock progression, and instant Credits/XP synchronization across topbar and sidebar with zero page reload.
- **Adaptive Next-Drill Recommendations**: Dynamically pairs recurring writing error patterns with targeted lessons and lab briefs.

### Instructor Cohort Console (RBAC Protected)
- **Role-Gated Onboarding**: Teachers sign up with a cohort code and `INSTRUCTOR_INVITE_CODE`, skipping the student placement quiz and landing directly in the Instructor Console with a `Staff` badge.
- **2×3 Cohort Telemetry Grid**: Tracks Active Starters, 2-Loop Revision Rate, Unaided Baseline → Transfer averages, Unscored Review Queue, Paired Uplift (`n`), and AI Cost / Review in INR.
- **Bulk Roster Import & First-Time Setup Codes**: Import `Name,Email` rosters via a centered modal with automatic seat-cap enforcement; imported learners redeem their 6-digit setup code directly from Login (`"Have an invite / setup code?"`).
- **Quiet Nudge Cooldowns**: Send calm in-app (and optional email) reminders with built-in 24-hour cooldown state (`Nudged (24h)`).
- **Calibration, Human Override & Exports**: 19 calibration benchmark samples with task filtering, manual rubric score override modal, **Pseudonymous CSV & External Minimal CSV**, **Full CSV**, and **Outcome PDF** generation (`reportlab`).

### AI Chat Coach & Projects Workspace
- **Context-Aware AI Chat**: Upload PDF/text documents, manage multi-turn conversations, and reference prior chat threads.
- **Projects Editor**: Long-form document workspace with live grammar checking, autosave, and dark/light theme parity.

### Privacy, Auth & DPDP Compliance
- **Fail-Closed 18+ & Pilot Privacy Consent Gate**: Enforced during signup and on first login for bulk-imported or legacy accounts.
- **Unverified-Email Login Recovery**: `403` responses surface an inline `"Enter OTP / Resend verification code"` recovery flow instead of locking users out.
- **Data Erasure**: Full user & training-data deletion endpoints aligned with DPDP principles.

## System Architecture

<p align="center">
  <img src="docs/images/architecture.png" alt="WriteWisely System Architecture" width="100%" />
</p>

## Tech Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React 18 · Vite 5 · Recharts · Lucide React · Font Awesome · Custom Monochrome Design System CSS |
| **Backend** | FastAPI · Uvicorn · Pydantic v2 · Motor (async MongoDB) · PyMongo · In-Memory Dev DB |
| **NLP & Scoring** | spaCy (`en_core_web_sm`) · SymSpell · Custom Grammar Rules · 5-Axis Rubric Engine |
| **AI / LLM Router** | Multi-provider fallback: Google Gemini · Groq · OpenRouter · Hugging Face |
| **Auth & Privacy** | JWT (`python-jose`) · `bcrypt` · 6-Digit Email OTP (MailerSend / dev fallback) · DPDP Consent Gate |
| **Reporting** | `reportlab` (Cohort Outcome PDF) · Blind & Full CSV Exporters · `pypdf` (Chat Document Context) |

## Repository Layout

| Path | Description |
|---|---|
| `frontend/src/App.jsx` | Root application shell, auth routing, theme persistence, and DPDP Consent Gate |
| `frontend/src/Auth.jsx` | Login, Signup (Student & Teacher invite code), OTP verification, `403` recovery, and Setup Code flow |
| `frontend/src/pages/Dashboard.jsx` | Main workspace rail, Overview KPIs, adaptive drills, Settings, and AI Chat interface |
| `frontend/src/pages/WritingLab.jsx` | 9-brief Placement Writing Lab, exam timer, originality telemetry, rubric inspector, and Draft Diff |
| `frontend/src/pages/InstructorConsole.jsx` | RBAC Instructor Console: 2×3 KPIs, Bulk Roster Import modal, Quiet Nudge, Calibration, Override & Exports |
| `frontend/src/pages/LearningHome.jsx` & `Lesson.jsx` | 30-level curriculum browser, interactive lessons, quizzes, and instant XP/Credits sync |
| `frontend/src/pages/Projects.jsx` | Long-form writing project manager and editor |
| `frontend/src/styles/design-system.css` & `Dashboard.css` | Monochrome zinc/obsidian Dark & clean paper Light design tokens and mobile responsiveness |
| `backend/main.py` & `backend/config.py` | FastAPI entry point, CORS, rate limiting, MongoDB / In-Memory DB bootstrap |
| `backend/routes/` | Modular API routers (`auth`, `learning`, `practice`, `instructor`, `analytics`, `project`, `chat`, `checker`, `notifications`) |
| `backend/services/` | LLM router, 5-axis rubric scorer, local spaCy/SymSpell grammar engine, email/OTP, and PDF/CSV exporters |
| `backend/data/` | JSON-driven curriculum (`lessons/level_01..30.json`, `quizzes/quiz_01..30.json`, `practice_templates.json`) |
| `docs/images/` | Architecture diagrams, workflow visuals, and Desktop/Mobile UI screenshots |

## Quick Start

### Prerequisites
- **Node.js** `18+` and **npm**
- **Python** `3.10+`
- **MongoDB** (optional for local development — you can run with `USE_IN_MEMORY_DB=true` for zero-setup testing)

### 1. Clone the Repository
```bash
git clone https://github.com/mujju-212/WriteWisely.git
cd WriteWisely
```

### 2. Start the Backend (FastAPI)
```bash
cd backend
python -m venv venv
# Windows: venv\Scripts\activate
source venv/bin/activate
pip install -r requirements.txt
python -m spacy download en_core_web_sm
```

Run with **zero-setup In-Memory DB** (ideal for quick local testing):
```bash
USE_IN_MEMORY_DB=true \
AUTO_START_LOCAL_MONGO=false \
ALLOW_OTP_DEV_FALLBACK=true \
INSTRUCTOR_INVITE_CODE=PILOT-TRAINER-2026 \
uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Or run with **MongoDB** (configure `backend/.env` first):
```bash
uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

### 3. Start the Frontend (React + Vite)
```bash
cd frontend
npm install
npm run dev
```

Open **`http://localhost:5173`** in your browser. Vite proxies `/api/*` automatically to `http://127.0.0.1:8000`.

## Environment Configuration

Create `backend/.env` for persistent or production deployments:

| Variable | Required | Description |
|---|---|---|
| `JWT_SECRET` | Yes (Prod) | Strong random secret (32+ chars) for signing JWT tokens |
| `MONGODB_URL` | Prod | MongoDB connection string (e.g., `mongodb://localhost:27017/writewisely` or Atlas URI) |
| `USE_IN_MEMORY_DB` | No | Set `true` to run with an in-memory database (no MongoDB required) |
| `AUTO_START_LOCAL_MONGO` | No | Set `false` when using Atlas or In-Memory DB |
| `INSTRUCTOR_INVITE_CODE` | Recommended | Invite code required to unlock the Instructor Console during Teacher signup |
| `GEMINI_API_KEY` | Recommended | Primary LLM key for 5-axis rubric scoring, Hints-Only coaching, and AI Chat |
| `GROQ_API_KEY` / `OPENROUTER_API_KEY` / `HUGGINGFACE_API_KEY` | Optional | Automatic fallback LLM providers |
| `MAILERSEND_API_KEY` & `MAILERSEND_FROM_EMAIL` | Prod | Transactional email delivery for OTPs, welcome setup codes, and Quiet Nudges |
| `ALLOW_OTP_DEV_FALLBACK` | Dev Only | Set `true` in local dev to log 6-digit OTPs to the backend console |
| `RATE_LIMIT_ENABLED` | Prod | Enables API rate limiting (`true` in production) |

## API Reference

| Prefix | Highlights |
|---|---|
| `/api/auth` | `POST /signup`, `POST /login`, `POST /verify-otp`, `POST /resend-otp`, `POST /verify-reset-otp`, `POST /reset-password`, `POST /consent`, `DELETE /account` |
| `/api/learning` | `GET /levels`, `GET /lessons/{level}`, `POST /lessons/{level}/complete`, `GET /quizzes/{level}`, `POST /quizzes/{level}/submit`, `GET /recommended-drills` |
| `/api/practice` | `GET /templates`, `GET /templates/{task_id}`, `POST /check-live` (Hints-Only), `POST /submit` (5-axis rubric + originality telemetry) |
| `/api/instructor` | `GET /overview`, `GET /roster`, `POST /roster/import`, `POST /nudge`, `GET /queue`, `POST /override`, `GET /calibration`, `GET /export/csv`, `GET /export/pdf` |
| `/api/analytics` | `GET /overview`, `GET /detailed`, `GET /export` |
| `/api/project` | Full CRUD for long-form writing projects |
| `/api/chat` | Multi-thread AI chat coach, PDF/text context upload, and cross-chat referencing |
| `/api/checker` | Low-latency local spaCy + SymSpell grammar and spelling pipeline |
| `/api/notifications` | In-app notifications, Quiet Nudges, and read-state management |

## Testing & Developer Utilities

```bash
# Frontend production build check
cd frontend && npm run build

# Backend unit & E2E tests
cd backend && python -m unittest discover -s tests

# Full backend integration smoke test
cd backend && python test_backend_full.py

# Seed a demo learner account with sample progress & analytics
cd backend && python seed_demo_account.py
```

## Troubleshooting

<details>
<summary><strong>403 Forbidden on Login ("Please verify your email first")</strong></summary>

- Click the inline **"Enter OTP / Resend verification code →"** button directly inside the Login error banner to verify your account without re-registering.
- In local dev, ensure `ALLOW_OTP_DEV_FALLBACK=true` is set and read the 6-digit OTP from the backend console log.

</details>

<details>
<summary><strong>Writing Lab Submissions Show "Saved as Unscored — Queued for Instructor Review"</strong></summary>

- This is the intended fail-safe behavior when no LLM provider key (`GEMINI_API_KEY`, `GROQ_API_KEY`, etc.) is configured in `backend/.env`.
- Add a valid LLM API key and restart the backend to enable automated 5-axis rubric scoring and live Hints-Only coaching, or score queued drafts manually from the **Instructor Console → Review & Override Queue**.

</details>

<details>
<summary><strong>MongoDB Connection Refused (WinError 10061)</strong></summary>

- Either start your local MongoDB service (`mongod`) or launch the backend with `USE_IN_MEMORY_DB=true AUTO_START_LOCAL_MONGO=false` for instant zero-dependency local testing.

</details>

## Security & DPDP Compliance

- Never commit `.env` files, real API keys, or production database credentials.
- Use a strong random `JWT_SECRET` (32+ characters) and disable `ALLOW_OTP_DEV_FALLBACK` in production.
- Restrict CORS origins in `backend/main.py` to your production frontend domain.
- Enforce `INSTRUCTOR_INVITE_CODE` for cohort trainer onboarding so Instructor Console routes remain strictly RBAC-protected.

## Contributors

<table>
  <tr>
    <td align="center">
      <a href="https://github.com/mujju-212">
        <img src="https://avatars.githubusercontent.com/u/193226973?v=4" width="120px;" alt="Mujutaba M N" style="border-radius:50%"/>
        <br />
        <sub><b>Mujutaba M N</b></sub>
      </a>
      <br />
      <sub>Project Lead & Core Developer</sub>
      <br />
      <a href="https://github.com/mujju-212"><img src="https://img.shields.io/badge/GitHub-mujju--212-181717?style=flat-square&logo=github" /></a>
    </td>
    <td align="center">
      <a href="https://github.com/Ashlesh25-art">
        <img src="https://avatars.githubusercontent.com/u/258234243?v=4" width="120px;" alt="Ashlesh" style="border-radius:50%"/>
        <br />
        <sub><b>Ashlesh</b></sub>
      </a>
      <br />
      <sub>Developer</sub>
      <br />
      <a href="https://github.com/Ashlesh25-art"><img src="https://img.shields.io/badge/GitHub-Ashlesh25--art-181717?style=flat-square&logo=github" /></a>
    </td>
    <td align="center">
      <a href="https://github.com/nandeeshbm">
        <img src="https://avatars.githubusercontent.com/u/203605015?v=4" width="120px;" alt="Nandeesh BM" style="border-radius:50%"/>
        <br />
        <sub><b>Nandeesh BM</b></sub>
      </a>
      <br />
      <sub>Developer</sub>
      <br />
      <a href="https://github.com/nandeeshbm"><img src="https://img.shields.io/badge/GitHub-nandeeshbm-181717?style=flat-square&logo=github" /></a>
      <a href="https://www.linkedin.com/in/nandeesh-bm-696546301"><img src="https://img.shields.io/badge/LinkedIn-nandeesh--bm-0A66C2?style=flat-square&logo=linkedin" /></a>
    </td>
    <td align="center">
      <a href="https://github.com/SKDARSHAN22">
        <img src="https://github.com/SKDARSHAN22.png?size=120" width="120px;" alt="SK Darshan" style="border-radius:50%"/>
        <br />
        <sub><b>SK Darshan (SKDARSHAN22)</b></sub>
      </a>
      <br />
      <sub>Developer</sub>
      <br />
      <a href="https://github.com/SKDARSHAN22"><img src="https://img.shields.io/badge/GitHub-SKDARSHAN22-181717?style=flat-square&logo=github" /></a>
    </td>
  </tr>
</table>

## License

This project is currently unlicensed. If you intend reuse, please add a `LICENSE` file (e.g., [MIT](https://choosealicense.com/licenses/mit/)).
