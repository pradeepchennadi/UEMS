# UEMS – System Architecture

UEMS is a web-based examination management demonstration system built using React 19, Flask and SQLite.

## 1. High-Level Architecture

```mermaid
flowchart TD
    A[Users: Admin / COE / Faculty / Student] --> B[React 19 Frontend]
    B <-->|HTTP / JSON| C[Flask REST API]
    C --> D[Authentication and Role Permissions]
    D --> E[Examination Management Logic]
    E <-->|SQL Queries| F[(SQLite Database)]
    C --> G[Static Files and Uploaded Assets]
```

## 2. Deployment Architecture

```mermaid
flowchart TD
    A[Developer] --> B[GitHub Repository]
    B --> C[Docker Build]
    C --> D[Docker Image]
    D --> E[Cloud Hosting]
    E --> F[Gunicorn]
    F --> G[Flask Application]
    G <--> H[(SQLite Database)]
    I[User Browser] <-->|HTTP / HTTPS| E
```

## 3. Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, JavaScript, CSS |
| Backend | Python, Flask |
| API | Flask REST endpoints |
| Database | SQLite |
| WSGI | Gunicorn |
| Containerization | Docker, Docker Compose |
| Build | Node.js, npm |
| CI | GitHub Actions |
| Deployment configuration | Render |

## 4. Runtime Details

- Application entry point: `run:app`
- Health endpoint: `/healthz`
- HTTP listener: `0.0.0.0:$PORT`
- Database path: Configured using `UEMS_DB`
- Frontend: Prebuilt React bundle served from `static/`
- Local persistence: Docker named volume `uems_data`

## 5. Database and Deployment Considerations

The application currently uses Python's built-in `sqlite3` module. It is not PostgreSQL-backed.

Docker Compose uses a named volume for local persistence. Cloud deployments require persistent storage if application changes must survive restarts and redeployments.

This is a demonstration application and is not production-ready university infrastructure.
