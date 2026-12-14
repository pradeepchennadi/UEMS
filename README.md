
# UEMS — University Examination Management System

<p align="center">
  <strong>A role-based examination management platform built with React, Flask and SQLite.</strong>
</p>

<p align="center">
  <img src="static/logo.png" width="110" alt="UEMS Logo">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-Backend-blue?logo=python">
  <img src="https://img.shields.io/badge/React-19-61DAFB?logo=react">
  <img src="https://img.shields.io/badge/Flask-API-black?logo=flask">
  <img src="https://img.shields.io/badge/SQLite-Database-003B57?logo=sqlite">
  <img src="https://img.shields.io/badge/Docker-Containerized-2496ED?logo=docker">
  <img src="https://img.shields.io/badge/GitHub-Actions-CI-blue?logo=githubactions">
</p>

<p align="center">
  <a href="https://github.com/pradeepchennadi/UEMS">Repository</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a> ·
  <a href="docs/DEPLOYMENT.md">Deployment Guide</a>
</p>

---

## Project Overview

UEMS is a demonstration platform designed to simplify university examination workflows through a centralized application.

It brings together student records, examination scheduling, hall planning, seating allocation, hall tickets, results and administrative operations.

**Key capabilities**
- Role-based dashboards and access permissions.
- Student management and academic records.
- Examination scheduling and conflict analysis.
- Visual examination hall planning and seating allocation.
- Hall ticket generation and examination operations.
- Reports, analytics and audit logs.

## Application Screenshots

### Login
![UEMS Login](docs/screenshots/login.png)

### Dashboard
![UEMS Dashboard](docs/screenshots/dashboard.png)

### Student Management
![Student Management](docs/screenshots/students.png)

### Examination Scheduling
![Examination Scheduling](docs/screenshots/exam-scheduling.png)

### Hall Allocation
![Hall Allocation](docs/screenshots/hall-allocation.png)

### Reports and Analytics
![Reports](docs/screenshots/reports.png)

---


# UEMS: University Examination Management System
**Generic demonstration build with synthetic DEMO DATA only.**

Student, mark, fee and schedule records are generated samples. Department, programme,
subject and hall names are placeholders that you can edit under University Configuration.
The application starts with generic sample university settings that can be customized.

## 1. Run it on your laptop (start here)
1. Install Python 3.10 or newer from https://www.python.org/downloads/ (on Windows tick **Add python.exe to PATH**).
2. Unzip the folder.
3. Windows: double-click `start.bat`. macOS or Linux, in a terminal inside the folder:

       python3 -m venv .venv
       .venv/bin/pip install -r requirements.txt
       .venv/bin/python run.py

4. Open **http://localhost:8000**. The first start creates the demo database.

Installing needs the internet once. After that it runs offline.

## 2. Show it to colleagues

### A. Same Wi-Fi, nothing to host (recommended for a meeting)
1. Windows: double-click `start-for-colleagues.bat`, choose an access code, and allow Python
   on **private networks** if the firewall asks.
   macOS or Linux: `HOST=0.0.0.0 DEMO_ACCESS_CODE=yourcode .venv/bin/python run.py`
2. Find your IPv4 address (`ipconfig` on Windows), for example `192.168.1.20`.
3. Colleagues open `http://192.168.1.20:8000` and enter the code.

Many campus and guest networks block devices from seeing each other. Test it with one phone
beforehand. If it fails, use a phone hotspot, or just project your own screen.

### B. A web link (Render + Docker)

The repository includes a Dockerfile and Render Blueprint for a disposable online demo.
Before publishing, ask the university for permission to use its name and logo on a public
website. Keep the GitHub repository private and use synthetic demo records only.

1. Run `cd web && npm install && npm run build` once to generate `web/package-lock.json` and verify the frontend build. Return to the project root.
2. Copy `.env.example` to `.env` for local Docker use and replace both secrets. Never commit `.env`.
3. Create a **private** GitHub repository and push the contents of this folder (not the ZIP).
   `run.py` and `Dockerfile` must be at the repository root.
4. In Render, connect the private repository and create a Docker Web Service, or use the
   included `render.yaml` Blueprint.
5. Set `DEMO_ACCESS_CODE` and `SECRET_KEY` as secret environment variables in Render.
   Set `DEMO_MODE=1`, `COOKIE_SECURE=1`, and `HOST=0.0.0.0`. Use `/healthz` as the health check.
6. Deploy. Your link will look like `https://your-service.onrender.com`. Share the access code
   only with the people reviewing the demo.

The free Render plan is suitable only for a disposable demo: it spins down after 15 minutes
of inactivity and its filesystem is ephemeral. SQLite data is lost on spin-down, restart, or
redeploy. Use a paid persistent disk or a separately managed database only after planning
the data migration and production requirements. Free services are not for production.

For exact Docker, Render, and CI/CD steps, see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

### C. A web link that keeps your changes (PythonAnywhere)
Free account limits (https://help.pythonanywhere.com/pages/FreeAccountsFeatures/, checked
8 Dec 2026): one web app, 512 MiB disk, and the app expires after one month.

1. Upload the zip in the **Files** tab. In a Bash console: `unzip UEMS-demo.zip`
   then `pip install --user -r uems/requirements.txt`
2. **Web** tab > Add a new web app > **Manual configuration** > a Python 3 version
   (the same version your console's `pip` belongs to).
3. Open the WSGI configuration file and replace its contents (change YOURNAME and the code):

       import os, sys
       sys.path.insert(0, "/home/YOURNAME/uems")
       os.environ["DEMO_ACCESS_CODE"] = "choose-a-code"
       os.environ["COOKIE_SECURE"] = "1"
       from run import app as application

4. Press **Reload**.

Docker and Compose configuration are provided for repeatable local and cloud builds. Review the
limitations below before using the demo with anyone outside the review group.

## 3. Demo accounts
Password for all: `Demo@123` (or click the account on the sign-in page).

| Username | Role |
|---|---|
| admin | Super Administrator |
| coe | Controller of Examinations |
| examcell | Examination Cell Staff |
| hod.aiml | HOD (AIML only) |
| faculty | Faculty (assigned classes only) |
| finance | Finance Staff |
| invigilator | Invigilator |
| student | Student A |

These are demonstration accounts, not production-secure authentication.

## 4. Demo script (about 12 minutes)
Use **Switch role** at the top right. To start clean again: sign in as admin > Settings > reset demo data.

| # | Role | What to do | What to say |
|---|---|---|---|
| 1 | admin | Student Management > Engineering and Technology > Department AIML > III Year > Section A | One path from university to section |
| 2 | admin | Click **Arrears** | Subject-level records, exportable to Excel and PDF |
| 3 | admin | Click Student A; open Attendance, Internal Marks, Arrears, Fee Details | One profile, twelve tabs |
| 4 | coe | Examination Scheduler > New examination session > name it, tick AIML > Create > **Generate timetable** | Regular and arrear papers are scheduled together |
| 5 | coe | Open **Demo Scheduling Session** > **Conflict analysis** > expand the affected students | A manual plan clashes; the system names who, why, and offers free slots |
| 6 | coe | Hall Plan Generator > Add new hall > add a row, click a bench number, Block, Save | Capacity follows the real seats |
| 7 | coe | Seating Allocation > pick one date and session, tick only SR-12, Allocate (it is refused) | It will not overfill a hall |
| 7b | coe | Choose All sessions, untick SR-12, Allocate > Approve a session > open a hall seat map | Every candidate gets one seat |
| 7c | coe | Examination Operations > Hall Tickets > **Generate hall tickets** | **Do this after any re-allocation**, or students have no ticket |
| 8 | student | My Timetable & Seat; then My Hall Ticket > Download | The student sees only their own record |
| 9 | hod.aiml | Student Management > All students & reports > Arrears > Excel | The HOD sees only AIML |

For step 7, pick a session with more than 12 candidates.

## 5. Modules
Dashboard per role; Student Management with reports and profiles; bulk Excel/CSV import with
preview and row errors; Examination Scheduler with drafts, comparison, manual moves, approval,
publishing and versions; Hall Plan Generator with visual editor, seating, reports and seat lookup;
Examination Operations (registration, eligibility, hall tickets with QR, invigilators, attendance,
malpractice, results, revaluation); Analytics; User Management; University Configuration;
notifications; audit logs; settings.

## 6. Limitations (read before anyone calls this "ready for real use")
- **Not production software.** No real identity system, password reset or two-step sign-in,
  no backups, and no independent security review.
- **Stack differs from the brief.** Package installs were unavailable while building, so it uses
  Flask, SQLite, a custom backtracking and local-search scheduler, React in JavaScript and
  hand-written CSS, in place of FastAPI, SQLAlchemy, PostgreSQL, OR-Tools, TypeScript and Tailwind.
- The scheduler finds a valid timetable by heuristic search; it does not prove it is the best one.
- SQLite and a single server process suit a demo, not university-wide concurrent use.
- Email and SMS are not connected. Notifications appear in the app only.
- Eligibility rules are demo values. Replace them with the approved regulation in Settings.
- Grades use a demo scale (pass mark 50).
- Student photographs are initials; the hall ticket has a box to affix a photo.
- The hall ticket QR holds a verification reference checked inside the app, not a public web page.
- Very large PDF exports stop at 2000 rows; Excel has all rows.

## For developers

    python tests/test_api.py          # end-to-end API tests on a temporary database
    cd web && npm install && npm run build   # rebuild static/app.js after changing web/src

Docker development:

    cp .env.example .env               # Windows: copy .env.example .env
    docker compose up --build -d
    docker compose ps
    docker compose logs -f uems
    docker compose down                # keeps the named database volume

Settings by environment variable: HOST, PORT, SECRET_KEY, DEMO_ACCESS_CODE, COOKIE_SECURE,
DEMO_MODE (0 hides one-click demo sign-in), UEMS_DB. See `docs/` for architecture, deployment,
and security notes.
