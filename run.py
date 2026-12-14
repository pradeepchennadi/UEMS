"""Start UEMS:  python run.py   (seeds the demo database on first start)."""
import os, sys, secrets
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "server"))
os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
if not os.environ.get("SECRET_KEY"):
    path = os.path.join(ROOT, "data", "secret.key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    os.environ["SECRET_KEY"] = open(path).read().strip()
import db, seed
if not os.path.exists(db.DB_PATH):
    print("Creating DEMO DATA (first start only)...")
    seed.run()
from core import app
import api_students, api_import, api_exams, api_ops, api_admin  # noqa: F401  (register routes)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    host = os.environ.get("HOST", "127.0.0.1")
    print(f"UEMS running at http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port}")
    app.run(host=host, port=port, threaded=True)
