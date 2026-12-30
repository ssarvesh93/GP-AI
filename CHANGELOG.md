# What changed

## 1.8.1

- Room noise no longer calls Drishti. Sound without a voice, such as a fan or a click, is not a command, and while nothing is recorded it is not sent to Sarvam. When Sarvam hears only the name, GP-AI checks it a second time.
- Drishti no longer says "Yes, doctor?" when it hears only its name. The screen says "I am listening" instead. The spoken words had also silenced the microphone, so the command that followed was missed and the name had to be said again.
- A short pause after the name no longer separates it from the command.
- The medical history and the list of commands stay open until the doctor closes them or asks for something else. Before, hearing the name again was enough to close them. New command: "Drishti, close this".
- The name of Drishti, commands to it and its replies stay out of the summary, the suggestions, the prescription and everything else the AI writes. This also holds for conversations that were recorded before. A summary that was written with them says that it can be written again. A person called Drishti, such as a relative, stays.
- Pages can be asked for in any usual words: "move to the next page", "go one page back", "take me to the medicines page", "page 3", or only "medicines". This also works while GP-AI asks the patient. The page changes without a spoken reply, so the next command can follow at once.
- "Drishti, show the history" shows the medical history. "Drishti, open history" opens the History page.
- After the name alone, a "yes" is not taken as a confirmation, because the patient may have said it. Say "Drishti, yes".

## 1.8.0

- **Hands-free questions.** After each question GP-AI listens by itself. When the patient stops talking, the reply is registered and the next question follows. No button and no yes or no is needed. A patient who only pauses is not cut off.
- The questions are in a small window for the doctor. The page stays where it was and can be used meanwhile. The window closes by itself at the end.
- The patient does not need the screen. If nothing was heard or the reply was not clear, GP-AI says so in the patient's language and asks again. After three tries it pauses. Silence is never saved as an answer. A patient can also ask to hear the question again.
- The doctor can pause, ask again, type a reply, or correct any earlier reply while GP-AI goes on. Replies from the patient still wait for the doctor's review.
- "Drishti, stop asking" no longer changes the page.

## 1.7.0

- **Photograph a paper report** on a laptop, tablet or phone. Reports has three buttons: Add a file, Take a photo, and Use my phone. Up to six pages become one report.
- Each photo is checked before it is used. GP-AI warns when it is too dark or blurred, shows no print, or has too little detail for small print, and offers to take it again. The doctor can enlarge it, and can use it anyway.
- **Use my phone** turns the doctor's phone into the camera for a patient who is open on a laptop. The phone scans a code, needs no sign-in, and the photos appear on the laptop by themselves. The code works for 15 minutes, only adds reports to that one patient, and shows no record.
- Drishti: "take a photo of the report", "take the photo" and "use my phone".
- When the AI could not read a report clearly, the report now says so and suggests taking the photo again.
- The screen of a phone or tablet stays on while Drishti is on, also without a recording. If the device stops the microphone because of a call or another app, GP-AI says so.

## 1.6.0

- **Drishti**, a voice assistant for the doctor. Start consultation opens the question whether the patient agreed. After that tick Drishti is on, says so on the screen, and carries out commands that begin with its name, such as "Drishti, open medicines". It goes off when the consultation is finalized or the page is left, and is offered again with the next one. The README has the list of commands.
- Drishti answers in text and with one short spoken line. Details are only on the screen. Its voice can be turned off by voice or with a button.
- Drishti asks before it saves anything. Approving the note and finalizing stay a press by the doctor. While GP-AI asks the patient questions, only "Drishti, stop asking" is carried out.
- Words meant for Drishti are kept apart from the conversation, so they do not reach the summary, the suggestions or the prescription. Its own voice is not recorded.
- It points out steps that may have been forgotten, with the command for each.
- Next appointment and reminder by voice. A reminder asked for during the consultation is scheduled when it is finalized. GP-AI signs in to the mail server at once, so a wrong setting is noticed while the patient is still there. WhatsApp and SMS are not connected, and Drishti says so.
- A lost connection, a full disk, a stopped microphone, used-up AI credit and speech that could not be turned into text are told in voice and text, and so is the recovery. Parts of a recording that could not be turned into text are tried again by themselves.
- A failed answer from the speech service (408 and 504) is tried again once before the part is marked as failed.
- To switch Drishti off, set `FEATURES_OFF=drishti`.

## 1.5.0

- The voice for patients is chosen by the app. It finds the patient's language from the conversation, uses a calm female voice made for that language, and changes when the patient changes language. Choosing a voice by hand (1.4.0) is gone.
- Medicines the doctor says in the conversation fill in the prescription. Each one shows the words it came from and waits until the doctor adds, corrects or dismisses it. Amounts that were not said stay empty. A consultation cannot be signed off while one is waiting. To switch it off, set `FEATURES_OFF=spoken_medicines`.
- While GP-AI asks the patient, the screen shows the whole conversation in English: every question and every reply.
- Answers and lines typed in an Indian language are translated into English, and the words as typed are kept beside the answer. Summaries and suggestions are always in English.

## 1.4.0

- Doctors can listen to the voices that ask patients questions, and choose one for each language and a speed. Open Account, then Voice for patient questions.
- English and Hindi questions now use Sarvam's newer voices in a medical style until the doctor chooses another. If a voice is withdrawn, the earlier one takes over.
- The app says when questions are spoken by the device's own robotic voice because Sarvam is off or its credit is used up.

## 1.3.1

- `--invite` and `--share` show the links only when they really open from outside. Before, the links were shown at once, although Cloudflare can take up to 30 minutes to publish a new one.
- If a network blocks the connection to Cloudflare, the app says so and what to do.

## 1.3.0

- **Let the AI ask until it has enough**: the doctor allows the topics once, and GP-AI then asks the patient question after question, following the answers, until every topic is complete.
- It stops by itself when the topics are complete, after 25 questions, when the doctor or patient stops it, and at once when an answer raises a critical alert.
- The doctor sees which topics have an answer and which are still open, and can confirm all answers together after reading them.

## 1.2.3

- `py start.py --invite "Dr Rao" "Dr Khan"` shares the app with a private link for each person. Use it when Cloudflare's email check does not let your doctors in.

## 1.2.2

- When Cloudflare asks a doctor for the email code again, the app says so and continues afterwards without losing typed text. Before, it said that GP-AI was not available.
- While the app is shared, `.tools/sharing.log` notes when a sign-in is accepted or refused, without names or addresses.

## 1.2.1

- Measurements heard in the conversation are filled in automatically, but become part of the record only when the doctor saves them. Values that version 1.2.0 saved by itself in consultations that are still open now wait for the doctor too.
- A heard value that would raise an alert is pointed out before it is saved.

## 1.2.0

- Reports, photos and scans are read by AI as soon as they are added.
- Measurements spoken during the conversation are saved by themselves and marked as heard.
- Doctors can change the limits that raise an alert, and put back the default.
- Warnings when medicines, diagnosis, findings and reports do not fit together.
- Area monitor on the Today page, and a database structure without names for the later epidemic dashboard.
- One command to update, an automatic copy of the records before each update, and one command to go back.
- New field for blood sugar, and for the area where a patient lives.

## 1.1.0

- Doctors can register, record consultations and get live suggestions, spoken questions and summaries.
- Sharing over the internet with named people, and a notice when the AI credit is used up.

## 1.0.0

- First version: patients, consultations, safety checks, clinical reasoning, reports, prescriptions, notes and follow-up.
