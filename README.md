# GP-AI

A web application that helps a general physician run an outpatient consultation: history, vital signs, safety checks, clinical reasoning, reports, prescription checks, notes, patient instructions and follow-up. The doctor makes and approves every decision.

> **Demonstration version. Use fictional patients only.** The safety limits, drug list and knowledge notes are examples and have not been clinically validated. See [Before real patients](docs/OPERATIONS.md#before-real-patients).

## Run it from VS Code

Install these once: [Python 3.11 or newer](https://www.python.org/downloads/), [Node.js 22 or newer](https://nodejs.org/), [Git](https://git-scm.com/downloads) and [VS Code](https://code.visualstudio.com/).

In a VS Code terminal:

```
git clone https://github.com/ssarvesh93/GP-AI.git
cd GP-AI
```

Then start the app.

| Windows | Mac or Linux |
| --- | --- |
| `py start.py` | `python3 start.py` |

The first start installs everything and takes a few minutes. Your browser then opens http://localhost:3000. Press `Ctrl+C` in the terminal to stop. Use the same command every time. In VS Code, `Ctrl+Shift+B` (`Cmd+Shift+B` on a Mac) does the same once you have opened the `GP-AI` folder.

### Demo accounts

All use the password `clinic-demo-2026`. The people and patients are invented.

| Email | What it shows |
| --- | --- |
| `doctor@demo.gpai` | The doctor's view. Open Ramesh Naik's draft to try a full consultation. |
| `admin@demo.gpai` | Doctor and administrator: users, activity record, knowledge library, system status |
| `doctor@second.gpai` | A second clinic, which cannot see the first clinic's patients |

### On a phone or tablet

Connect it to the same Wi-Fi, then add `--lan` to the start command. The terminal shows the address to open.

## API keys

The app runs without any key. Add these when you want the real service. Put them in `backend/.env`, never in code, GitHub or chat, then restart.

| What | Settings | Where to get it |
| --- | --- | --- |
| Real AI, option 1 | `AI_PROVIDER=sarvam` and `SARVAM_API_KEY` | https://dashboard.sarvam.ai |
| Real AI, option 2 | `AI_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` | https://platform.claude.com |
| Sending email | `MESSAGING_MODE=live` and the `SMTP_` settings | Your email provider |

SMS and WhatsApp sending, a licensed drug database and ABHA (ABDM) need a contract or registration first, then a small connector. Until then the app says clearly that they are not connected.

With a real AI key, age, sex and the clinical record are sent to that provider. The app removes the patient's name, contact details and ID numbers it recognises, but free text can still contain something identifying. The Claude model used here requires 30-day data retention by the provider.

## What is inside

| Folder | Contents |
| --- | --- |
| `frontend/` | Next.js and TypeScript screens |
| `backend/app/` | FastAPI service, safety rules, AI connection, database models |
| `backend/tests/` | Automated tests |
| `docs/OPERATIONS.md` | Backup, PostgreSQL, common problems, and what is needed before real patients |
| `CHECKPOINTS.md` | Saved stages of the work and how to return to one |

API reference while the app is running: http://localhost:8000/docs
