# Running GP-AI

Commands below run inside `backend/`. On Windows use `.venv\Scripts\python`; on Mac or Linux use `.venv/bin/python`. They are written as `python` here.

## Your own clinic instead of the demo

Start once with `--no-demo`, stop the app, then:

```
python -m app.manage create-clinic --name "My Clinic" --owner "Full Name" --email you@example.com --doctor
```

Start the app and open the link it printed to set your password.

Or choose **Register as a doctor** on the sign-in page.

## Doctors' registrations

A new doctor's medical registration is shown as not checked. An administrator confirms it in Admin, People, after looking it up with the medical council. Nobody can confirm their own. When a clinic has only one doctor, whoever runs the installation confirms it:

```
python -m app.manage verify-doctor --email doctor@example.com
```

`OPEN_REGISTRATION=false` closes the public registration page.

## Updates and patches

Each update is one command, run while no doctor is in a consultation. The app is away for a minute or two.

1. Tell the doctors: `python -m app.manage notice "GP-AI restarts at 9 pm for a few minutes."` Every open screen shows it within a minute.
2. Stop the app, then start it with `py start.py --update`, plus `--share ...` if you use it. On a Mac or Linux, use `python3`.
3. Remove the notice: `python -m app.manage notice`

What happens to the doctors' work:

- The database is copied to `backend/backups/` before it changes, then checked. If anything goes wrong, the copy is put back and the app says so. The ten newest automatic copies are kept.
- Text typed while the app is away stays on the doctor's screen and is saved when the app is back. The same is true for sound that was not sent yet, as long as the window stays open.
- After an update, open screens show "GP-AI was updated" with a Refresh button. They never reload by themselves. With `--share` the web address changes, so send the new link.

If a new version misbehaves:

- `py start.py --undo-update` goes back to the version that ran before. Records are copied first and kept. Only information that the older version has no place for is removed, and it stays in the copy.
- To switch off one feature without changing the version, put it in `backend/.env` and restart. For example `FEATURES_OFF=mismatch_check`. The names are `listening`, `spoken_values`, `report_reading`, `mismatch_check`, `area_monitor`, `continuous_questions`, `spoken_medicines` and `drishti`. Several are separated by commas. Records, notes and safety rules cannot be switched off.

For whoever writes a patch: raise `backend/app/version.py`, describe it in `CHANGELOG.md`, and run the tests. A database change goes into a new file in `backend/migrations/versions/`. It may add tables and columns but not remove or rebuild any, and a test checks this. That keeps updates quick and makes them possible to undo.

## Alert limits

Doctors change them on the Limits page. A change applies to the whole clinic, needs a reason, and is kept in the activity record. Each limit has a lowest and highest allowed value, so that an alert cannot be switched off by accident. Open consultations are checked again at once. Finished ones do not change.

## Values heard in the conversation

Heard values are filled in for the doctor, who saves, corrects or dismisses each one. Until then they are not used in the record, the note or the AI suggestions, and the consultation cannot be sent to review. A value that would raise an alert is pointed out at once.

A value is filled in only when the words name the measurement and give a possible number. Questions, targets, earlier readings and other people's readings are left out. The sentence is kept with the value, encrypted. Speech recognition can mishear a number, so compare it with the device before you save. `FEATURES_OFF=spoken_values` stops this.

## Recordings

- Sound is stored encrypted in `backend/storage/`, about 155 MB for each hour, and is included in backups.
- Recording starts only after the doctor confirms that the patient agreed. That confirmation is stored in the patient's privacy record.
- A doctor can delete a recording. Its sound, text and conversation summary are removed. Text the doctor wrote, answers the patient gave, versions already finalized, and older backups are not changed.
- With a Sarvam key, the sound is sent to Sarvam. Before real patients, check its data retention and training settings in the Sarvam dashboard, and its agreement.
- The text does not say who spoke, so the AI can mix up the doctor and the patient. That is why every summary needs approval.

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
| "AI features cannot be used now" | The credit is used up. Add credit at https://dashboard.sarvam.ai under Settings, Billing. No restart is needed. The message goes away the next time an AI feature works. |
| The microphone is blocked | Allow it from the icon beside the web address. Open the app at `http://localhost:3000`, not at the network address. |
| "Not been turned into text" | The sound is safe. Check the key, the credit in your Sarvam account and the internet, then choose Turn it into text. |
| The internet address could not be opened | Check the internet connection. Some office or college networks block Cloudflare tunnels, so try a phone hotspot. |
| "AI could not read this report" | The original is kept. Choose Read with AI to try again, or enter the values yourself. |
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

## Not included yet

Telling speakers apart in a recording, the shared epidemic dashboard by region and disease, ABDM connection, SMS and WhatsApp delivery, online payment, and screens in languages other than English. These belong to later versions in the requirements document.

## Questions until the history is complete

The doctor chooses topics once, and GP-AI asks until each one is settled. The topics, what completes each one, the prepared questions and the limits are in `backend/app/clinical/interview.py`. They are a draft that the clinical lead has to approve.

- A topic counts as known only when the AI can point to words that really are in the record or in an answer. Otherwise GP-AI asks again, up to a limit for each topic, and then leaves the topic to the doctor as unclear.
- "I do not know" and "I prefer not to answer" are kept as they are and never count as a no.
- When the AI fails or its credit is used up, prepared questions take over.
- Each answer needs one AI request, so one patient can use up to 25.
- The requirements document says that the doctor sees every question before it is asked (FR-HAI-002). In this mode the doctor approves topics, not single questions. To keep to that requirement, set `FEATURES_OFF=continuous_questions`; choosing questions one by one still works.
