# GP-AI

A web application that helps a general physician run an outpatient consultation. It can listen to the conversation and suggest what to ask, and it covers history, vital signs, safety checks, clinical reasoning, reports, prescription checks, notes, patient instructions and follow-up. The doctor makes and approves every decision.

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

To make your own account, choose **Register as a doctor** on the sign-in page. It opens a new, empty clinic. To add a doctor to an existing clinic, its administrator uses Admin, People, **Register a person**.

### Get a newer version

Stop the app, run `git pull` in the `GP-AI` folder, and start it again with the same command. Your records are kept and the database is updated for you.

### On a phone or tablet

Connect it to the same Wi-Fi, then add `--lan` to the start command. The terminal shows the address to open. Browsers block the microphone there, because the address is not `https`. Use the microphone on the computer that runs the app, or use `--share`, below.

### Let someone elsewhere test it over the internet

Start the app with the other person's email address:

```
py start.py --share doctor@example.com
```

On a Mac or Linux, use `python3`. For several people, put a space between the addresses. The terminal then shows an `https` link and a short message to send them. They enter their email, receive a code from Cloudflare, and are in. The microphone works, because the link is secure. Nobody else can get in.

- Your computer must stay awake and online, with the terminal open. The link stops when you stop the app, and it changes every time.
- They use your Sarvam credit, and everything they enter is stored on your computer.
- The first use downloads Cloudflare's free `cloudflared` program. No account is needed. Traffic passes through Cloudflare, under its [terms](https://www.cloudflare.com/website-terms/).
- After about four hours they may need to reload the page and enter a new code.
- This is for testing with invented patients. It is not a way to run a clinic.

## Listening to a consultation

1. Open a patient, start a consultation, and choose **Turn on the microphone**. Confirm that the patient agreed, then start.
2. Talk as usual. Every few seconds the sound is saved in the patient's record and turned into English text, from English, Hindi, Marathi, Konkani and most other Indian languages.
3. Choose **Show suggestions** when you want to read what the AI suggests. It stays hidden until then.
4. Choose **Let the AI ask** and the app speaks that question to the patient in their language. The patient can speak or type the answer, and you confirm it.
5. Choose **Stop recording**. A summary of the conversation is written. Correct it, then approve it.
6. **Patient summary** shows a summary of the whole history. It is stored, and written again only when the record has changed.

Speech needs a Sarvam key:

1. Sign up at https://dashboard.sarvam.ai and create a key under API Keys.
2. Open `backend/.env` in VS Code. Find these two lines and change them to:

   ```
   AI_PROVIDER=sarvam
   SARVAM_API_KEY=your-key
   ```

3. Save, stop the app with `Ctrl+C`, and start it again.

Both lines are needed. Without them the recording is still saved, you can type what was said, and saved sound can be turned into text later.

### When the Sarvam credit runs out

Every doctor sees a notice that AI features cannot be used because the credit is used up. Recording, notes and safety checks keep working. Add credit at https://dashboard.sarvam.ai under Settings, Billing. AI features then work again on the next use, without a restart, and recordings made meanwhile can be turned into text.

## API keys

The app runs without any key. Add these when you want the real service. Put them in `backend/.env`, never in code, GitHub or chat, then restart.

| What | Settings | Where to get it |
| --- | --- | --- |
| Real AI and speech | `AI_PROVIDER=sarvam` and `SARVAM_API_KEY` | https://dashboard.sarvam.ai |
| Claude for the text work | `AI_PROVIDER=anthropic` and `ANTHROPIC_API_KEY`. Speech still needs `SARVAM_API_KEY`. | https://platform.claude.com |
| Sending email | `MESSAGING_MODE=live` and the `SMTP_` settings | Your email provider |

SMS and WhatsApp sending, a licensed drug database and ABHA (ABDM) need a contract or registration first, then a small connector. Until then the app says clearly that they are not connected.

With a real AI key, age, sex and the clinical record are sent to that provider. The app removes the patient's name, contact details and ID numbers it recognises, but free text can still contain something identifying. While the microphone is on, the sound itself goes to Sarvam, including the patient's voice and any name spoken aloud. The Claude model used here requires 30-day data retention by the provider.

## What is inside

| Folder | Contents |
| --- | --- |
| `frontend/` | Next.js and TypeScript screens |
| `backend/app/` | FastAPI service, safety rules, AI connection, database models |
| `backend/tests/` | Automated tests |
| `docs/OPERATIONS.md` | Backup, PostgreSQL, common problems, and what is needed before real patients |
| `CHECKPOINTS.md` | Saved stages of the work and how to return to one |

API reference while the app is running: http://localhost:8000/docs
