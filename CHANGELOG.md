# What changed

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
