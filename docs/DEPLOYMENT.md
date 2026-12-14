# Deployment guide

## Fast local Docker run

1. Install Docker Desktop (Windows/macOS) or Docker Engine + Compose (Linux).
2. Copy `.env.example` to `.env`.
3. Replace `SECRET_KEY` and `DEMO_ACCESS_CODE` with unique random values.
4. Run `docker compose up --build -d`.
5. Open `http://localhost:8000`.
6. Check health with `docker compose ps` or `http://localhost:8000/healthz`.
7. Stop with `docker compose down`. The named `uems_data` volume remains.

To remove the local demo database as well, use `docker compose down -v`.

## Render demo deployment

1. Push the contents of this repository to a **private** GitHub repository.
2. In Render, create a new **Web Service** and connect that repository.
3. Select **Docker** as the runtime. Keep the Dockerfile path as `./Dockerfile` and
   the root directory as the repository root.
4. Choose the Free instance for a disposable demo, if available for the account.
5. Set these environment variables in Render:
   - `DEMO_MODE=1`
   - `COOKIE_SECURE=1`
   - `HOST=0.0.0.0`
   - `DEMO_ACCESS_CODE` = a private access code
   - `SECRET_KEY` = a long, random secret
6. Use `/healthz` as the health check path.
7. Deploy and open the generated `onrender.com` URL. Share both the URL and access
   code only with the intended mentor/reviewers.

### Demo data persistence

A free instance with ephemeral storage may lose the SQLite database on restart,
sleep, or redeploy. That is acceptable only for a disposable demonstration. If
changes must persist, select a plan/host that supports a persistent disk and mount
it at `/app/data`, or wait for the planned production database migration.

### Optional CI-gated deployment

The included GitHub Actions workflow runs the backend test suite, builds the React
bundle, and verifies the Docker image. To deploy only after those checks pass:

1. Keep Render Auto-Deploy disabled.
2. Create a Render deploy hook for the service.
3. Add the hook URL to GitHub repository Actions secrets as
   `RENDER_DEPLOY_HOOK_URL`.
4. Push to `main`. The workflow triggers the Render deploy hook after CI passes.

Do not paste the deploy hook URL into source files or chat.
