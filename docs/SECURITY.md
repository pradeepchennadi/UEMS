# Security notes

This repository is a demonstration build, not an approved production university
information system.

- Keep the GitHub repository private while developing.
- Never commit `.env`, database files, backups, access codes, or real student data.
- Set a long random `SECRET_KEY` and a separate `DEMO_ACCESS_CODE` in the host's
  secret/environment settings.
- Keep `COOKIE_SECURE=1` on HTTPS hosting.
- Share the demo access code only with intended reviewers. It gates API access,
  but all demo roles are intentionally available after the gate.
- Demo accounts and the shared demo password are not production authentication.
- Use synthetic demo records only. Do not upload actual student records.
- Before production, implement institutional identity integration, MFA where
  required, password lifecycle, stronger authorization review, audit retention,
  backup/restore procedures, monitoring, incident response, and a PostgreSQL
  migration with concurrency testing.
