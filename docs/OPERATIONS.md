# Running GP-AI

Commands below run inside `backend/`. On Windows use `.venv\Scripts\python`; on Mac or Linux use `.venv/bin/python`. They are written as `python` here.

## Your own clinic instead of the demo

Start once with `--no-demo`, stop the app, then:

```
python -m app.manage create-clinic --name "My Clinic" --owner "Full Name" --email you@example.com --doctor
```

Start the app and open the link it printed to set your password.

## Start again with fresh demo data

Stop the app, delete `backend/gpai.db` and `backend/storage/`, and start it again. This removes every local record.

## Backup and restore

```
python -m app.manage backup
python -m app.manage restore backups/gpai-YYYYMMDD-HHMMSS.zip
```

Stop the app before a restore. Also keep a private copy of `backend/.env`, stored apart from the backups. A backup cannot be read without its encryption key. To change the key, put the new one first and keep the old one after a comma.

## PostgreSQL

SQLite is for one computer. For a server, create a role that is not a superuser, so that the database itself also keeps clinics apart:

```sql
CREATE ROLE gpai_app LOGIN PASSWORD 'choose-a-strong-password' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE gpai OWNER gpai_app;
```

Set `DATABASE_URL` in `backend/.env` and run `python -m app.manage migrate`. Back up with `pg_dump` and copy the storage folder. `ENVIRONMENT=production` refuses SQLite and the development key, and requires two-step sign-in.

## Common problems

| Message | What to do |
| --- | --- |
| Port 3000 or 8000 is already in use | Close the other GP-AI window, then start again. |
| `py` or `python3` is not found | Reinstall Python. On Windows, tick "Add python.exe to PATH". |
| An AI review did not finish | Check the key and `AI_PROVIDER` in `backend/.env`, then restart. The rest of the consultation keeps working. |
| Forgotten password | An administrator opens Admin, People, Reset password and shares the link. |

## Before real patients

This version is a working first release, not a cleared clinical product. Complete these first:

1. A clinical lead reviews and approves every safety limit, knowledge note and piece of wording.
2. A licensed, maintained drug database replaces the demonstration list.
3. The AI provider is tested with real keys on a set of reviewed clinical cases, and its data agreement is signed.
4. Legal and regulatory review covers the DPDP Act, telemedicine rules and whether the software counts as a medical device.
5. It is hosted over HTTPS with PostgreSQL, monitored backups and a tested restore.
6. An independent security test is done and its findings are fixed.
7. A supervised pilot runs with a clear way to report and stop unsafe behaviour.

## Not in version 1

Voice, scanned report reading (OCR), ABDM connection, SMS and WhatsApp delivery, online payment, and languages other than English. These belong to later versions in the requirements document.
