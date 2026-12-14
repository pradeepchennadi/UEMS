# UEMS architecture (demo deployment)

UEMS is currently a Flask + SQLite application that serves a prebuilt React bundle
from `static/`. The `web/src/` tree is the frontend source; the Docker build runs
its esbuild script and copies the generated bundle into the runtime image.

## Runtime

- Flask application entry point: `run:app`
- Production WSGI server: Gunicorn
- HTTP listener: `0.0.0.0:$PORT`
- Health endpoint: `/healthz`
- Database: SQLite file selected by `UEMS_DB`
- Demo database is initialized by `run.py` on first startup.

The container runs as a non-root user. Local Docker Compose stores SQLite data in
the named `uems_data` volume. A cloud host must provide persistent storage if demo
changes must survive restarts and deployments. A free ephemeral instance is only
suitable for a disposable demonstration.

## Important limitation

The current data layer uses `sqlite3` directly. It is not a PostgreSQL-backed
application. Do not point `UEMS_DB` at a PostgreSQL URL. A PostgreSQL migration
requires a planned data-access and SQL compatibility change, plus migration and
restore tests.
