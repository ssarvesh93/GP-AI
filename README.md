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

Pick a time when no doctor is in the middle of a consultation. Stop the app with `Ctrl+C`, then start it with:

```
py start.py --update
```

On a Mac or Linux, use `python3`. If you start with `--share`, add it as usual: `py start.py --update --share doctor@example.com`. If your version does not know `--update` yet, run `git pull` and start as before.

Your records are kept. They are copied to `backend/backups/` before the database changes, and put back by themselves if the change fails. To return to the version before, stop the app and run `py start.py --undo-update`. [More about updates](docs/OPERATIONS.md#updates-and-patches).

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
- Cloudflare asks for a new code after four hours at most, sometimes sooner. The app then shows "Confirm your email again". What they typed stays on the screen. They should open the link in Chrome, Edge or Safari itself, not inside WhatsApp or Gmail.
- This is for testing with invented patients. It is not a way to run a clinic.

### If the email check does not let your doctors in

Some visitors see the page but the app stays closed, because Cloudflare's email check refuses its requests. Stop the app and share it with private links instead:

```
py start.py --invite "Dr Rao" "Dr Khan"
```

The links appear only when they work from outside. Cloudflare usually needs a minute to publish a new link, and sometimes up to 30 minutes. Do not restart while it waits, because each start makes new links. If the app says that the network blocks the connection, use a phone hotspot.

The window prints one link for each name. Send each person their own link privately, and send all of it, including the part after `#`. No code is needed. Whoever has a link can open the app, so ask them not to pass it on. All links stop working when you stop the app.

## Listening to a consultation

1. Open a patient, start a consultation, and choose **Turn on the microphone**. Confirm that the patient agreed, then start.
2. Talk as usual. Every few seconds the sound is saved in the patient's record and turned into English text, from English, Hindi, Marathi, Konkani and most other Indian languages.
3. Choose **Show suggestions** when you want to read what the AI suggests. It stays hidden until then.
4. Choose **Let the AI ask** and the app speaks that question to the patient in their language. With the microphone on, GP-AI registers the reply when the patient stops talking and goes on by itself. A small window shows you what is happening, and your page stays usable. The patient does not need to see the screen. If a reply is missing or unclear, GP-AI asks again, and pauses after three tries. Press **Pause** before you speak yourself. You review the replies afterwards.
   Or choose **Let the AI ask until it has enough**. You allow the topics once, and the app then asks one question after another until those topics are complete. You review all answers afterwards.
   The questions are spoken in the patient's language, which GP-AI finds by itself while the microphone is on. The screen shows every question and reply in English. To hear the voices, open **Account**.
   Say the medicines aloud, for example "take paracetamol 500 mg, one tablet, three times a day, for five days". They appear under **Medicines**, where the doctor checks and adds them.
5. Say measurements aloud, such as "oxygen is 94" or "temperature is 101". They are filled in under Examination, marked **Heard, not saved**. Check them and choose **Save**, or correct or dismiss them. Nothing becomes part of the record until you do. If a heard value would raise an alert, you are told at once
6. Choose **Stop recording**. A summary of the conversation is written. Correct it, then approve it.
7. **Patient summary** shows a summary of the whole history. It is stored, and written again only when the record has changed.

### Drishti, the voice assistant

**Start consultation** asks at once whether the patient agreed. After that tick, choose **Record, with Drishti**, or **Only Drishti, do not record**. The screen says "Drishti is on, and ready for your service". Say "Drishti" first, then what you need. You can pause after the name. The screen then says "I am listening". What you open stays open until you close it, say "Drishti, close this", or ask for something else.

| To | Say "Drishti", then for example |
| --- | --- |
| Move around | examination; move to reports; open medicines; page 3; next page; previous page; close this |
| Photograph a report | take a photo of the report; take the photo; use my phone |
| Look and analyse | show medical history; present your analysis; analyse the reports; show suggestions; hide suggestions; check the medicines |
| Talk with the patient | suggest questions; ask the patient; stop asking; start recording; stop recording; summarise the conversation |
| Write | complaint is fever for three days; diagnosis is viral fever; write in the plan: rest and fluids; note that the pain is worse at night |
| Medicines and values | prescribe paracetamol 500 mg twice daily for five days; oxygen is 97; save the values; save the medicines |
| Next appointment | schedule the next appointment in two weeks; follow up on 15 January; set up a reminder by email; cancel the reminder |
| Finish | what did I forget; prepare the note; return to draft; finish the consultation; print |
| Answer or control Drishti | yes; cancel; mute; speak; help; turn off |

Drishti asks before anything is saved. Approving the notes, finalizing, choosing a report file and printing need your own press. It goes off when you finalize or leave the consultation. If Drishti is also the name of the patient or somebody in the room, only words that are clearly a command count.

A reminder uses the contact saved for the patient and needs the patient's permission. It is scheduled when you finalize, and goes out at 10 am the day before. It needs the email settings below.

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

## Reports, warnings and limits

- **Reports.** Under Reports, add PDFs, photos or scans, one or more at a time. The AI reads each one straight away and shows its findings, the values and what you should check. Everything stays marked as unchecked until you compare it with the original. Text reports are sent without the patient's name. Photos and scans are sent as they are, including any name printed on them.
- **A paper report.** Choose **Take a photo** on any device. On a phone or tablet, use the camera on the page, or **Use the camera app**. On a laptop, choose **Use my phone**, because most laptop cameras cannot show small print: scan the code with the phone, take the photos there, and they appear on the laptop. Each photo is checked for light and sharpness, and up to six pages become one report.
  - The phone must be able to reach GP-AI, so start it with `--invite`, `--share` or `--lan`. With `--share`, the phone is also asked for an allowed email address. With `--lan`, the phone uses its camera app, because browsers show a camera in a page only on secure addresses.
- **Does it fit together?** Beside each consultation, GP-AI points out medicines, diagnoses, findings and reports that do not match. Fixed checks run on every change. The AI looks again a few seconds after the diagnosis, a medicine or a report changes. Nothing is changed or blocked.
- **Limits.** Doctors can change the numbers that raise an alert for vital signs, with a reason, and put back the default at any time.
- **Area monitor.** The Today page counts illnesses and symptoms by week and area, without names. [What is stored](docs/AREA-DATA.md).

AI reading of reports and the AI match check need a key, below. Without one, values are still read from text PDFs and the fixed checks still run.

## API keys

The app runs without any key. Add these when you want the real service. Put them in `backend/.env`, never in code, GitHub or chat, then restart.

| What | Settings | Where to get it |
| --- | --- | --- |
| Real AI and speech | `AI_PROVIDER=sarvam` and `SARVAM_API_KEY` | https://dashboard.sarvam.ai |
| Claude for the text work | `AI_PROVIDER=anthropic` and `ANTHROPIC_API_KEY`. Speech still needs `SARVAM_API_KEY`. | https://platform.claude.com |
| Sending email | `MESSAGING_MODE=live` and the `SMTP_` settings | Your email provider |

SMS and WhatsApp sending, a licensed drug database and ABHA (ABDM) need a contract or registration first, then a small connector. Until then the app says clearly that they are not connected.

With a real AI key, age, sex and the clinical record are sent to that provider. The app removes the patient's name, contact details and ID numbers it recognises, but free text can still contain something identifying. Photos and scans of reports are sent as pictures, so a printed name goes with them. `AI_READ_IMAGES=false` stops that. While the microphone is on, the sound itself goes to Sarvam, including the patient's voice and any name spoken aloud. With **Only Drishti**, every piece of speech also goes to Sarvam to look for commands, but GP-AI keeps neither the sound nor the words. The lines Drishti speaks are fixed sentences without patient details. The patient's phone number and email address are never sent to an AI; the reminder goes to your own mail server. The Claude model used here requires 30-day data retention by the provider.

## What is inside

| Folder | Contents |
| --- | --- |
| `frontend/` | Next.js and TypeScript screens |
| `backend/app/` | FastAPI service, safety rules, AI connection, database models |
| `backend/tests/` | Automated tests |
| `docs/OPERATIONS.md` | Backup, PostgreSQL, common problems, and what is needed before real patients |
| `docs/AREA-DATA.md` | What the area monitor stores, and how the later epidemic dashboard can use it |
| `CHANGELOG.md` | What changed in each version |
| `CHECKPOINTS.md` | Saved stages of the work and how to return to one |

API reference while the app is running: http://localhost:8000/docs
