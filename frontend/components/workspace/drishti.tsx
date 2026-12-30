"use client";
import { AlertTriangle, Check, CircleHelp, Mic, Power, Volume2, VolumeX, X } from "lucide-react";
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { api, errorText } from "@/lib/api";
import { ask, useConnection } from "@/lib/connection";
import { CHANNELS, day, today, VITALS } from "@/lib/format";
import type { Channel, Encounter, VitalKey, Workspace } from "@/lib/types";
import type { Command, ListeningApi } from "@/lib/use-listening";
import type { CaseFields } from "@/lib/use-workspace";
import { prepare, quiet, speak } from "@/lib/voice";
import { useMe } from "../session";
import { Button, Checkbox, Spinner, useToast } from "../ui";
import { details, fieldsOf, missing, SAID } from "./medicine-step";
import type { StepProps } from "./shared";

type TextField = "complaint" | "history" | "examination" | "assessment" | "plan" | "investigations_ordered" | "follow_up_note";
const FIELD: Record<TextField, [label: string, step: string]> = {
  complaint: ["Chief complaint", "history"], history: ["History", "history"], examination: ["Examination", "exam"], assessment: ["Working diagnosis", "assessment"],
  plan: ["Management plan", "plan"], investigations_ordered: ["Tests ordered", "plan"], follow_up_note: ["Follow-up note", "plan"],
};
const BY_STEP: Record<string, TextField> = { history: "history", exam: "examination", assessment: "assessment", tests: "investigations_ordered", plan: "plan" };
const COMMANDS: [string, string[]][] = [
  ["Move around", ["open history", "open examination", "open assessment", "open reports", "open medicines", "next", "go back", "close this"]],
  ["Look and analyse", ["show medical history", "present your analysis", "analyse the reports", "take a photo of the report", "use my phone", "upload a report", "show suggestions", "check the medicines"]],
  ["Talk with the patient", ["suggest questions", "ask the patient", "stop asking", "start recording", "stop recording", "summarise the conversation"]],
  ["Write", ["complaint is fever for three days", "write in the plan: rest and fluids", "prescribe paracetamol 500 mg twice daily for five days"]],
  ["Save", ["save the values", "save the medicines", "yes", "cancel"]],
  ["Next appointment", ["schedule the next appointment in two weeks", "follow up on 15 January", "set up a reminder by email", "cancel the reminder"]],
  ["Finish", ["what did I forget", "prepare the note", "return to draft", "finish the consultation", "print"]],
  ["Drishti itself", ["mute", "speak", "help", "turn off"]],
];
/** These do not put something else on the screen, so an open summary or list of commands stays until the doctor closes it. */
const STAYS = new Set(["unknown", "patient_summary", "mute", "unmute", "off", "yes", "no", "values", "prescribe", "save_values", "stop_recording", "hide_suggestions", "photo"]);
type Tip = { key: string; at: number; text: string; say: string };
/** Steps the doctor may have forgotten, in the order of the pages. `at`: the page after which it is worth saying. */
function forgotten(ws: Workspace, values: Encounter, features: Record<string, boolean>): Tip[] {
  if (ws.encounter.status !== "draft") return [];
  const tip = (missing: boolean, key: string, at: number, text: string, say: string) => (missing ? [{ key, at, text, say }] : []);
  const checked = ws.medication_check && !ws.medication_check.outdated, email = ws.reminder_options.find((o) => o.channel === "email");
  return [
    ...tip(Object.keys(ws.heard_waiting).length > 0, "values", -1, "Values were heard and are not saved", "save the values"),
    ...tip(ws.heard_medicines.length > 0, "heard", -1, "Medicines were heard and are not in the prescription", "save the medicines"),
    ...tip(!values.complaint.trim(), "complaint", 0, "The chief complaint is empty", "complaint is fever for three days"),
    ...tip(!Object.keys(ws.vitals).length, "vitals", 1, "No vital signs are recorded", "oxygen is 97 and pulse is 80"),
    ...tip(!!values.complaint.trim() && !ws.reasoning, "analysis", 1, "The case has not been analysed", "present your analysis"),
    ...tip(!values.assessment.trim(), "diagnosis", 2, "Your diagnosis is empty", "diagnosis is viral fever"),
    ...tip(features.report_reading && ws.documents.some((d) => d.analysis_status === "none"), "reports", 3, "A report has not been read", "analyse the reports"),
    ...tip(ws.orders.length > 0 && !checked, "check", 4, "The prescription has not been checked", "check the medicines"),
    ...tip(!values.plan.trim(), "plan", 5, "The management plan is empty", "write in the plan: rest and fluids"),
    ...tip(!values.follow_up_date, "date", 5, "No next appointment is set", "schedule the next appointment in one week"),
    ...tip(!!values.follow_up_date && !ws.encounter.reminder_channel && !email?.problem, "reminder", 4, "The patient gets no reminder of the next appointment", "set up a reminder by email"),
  ];
}
const LOST = "The connection is lost. Please keep this window open.";
const complete = (p: Pending) => (p.ticked === undefined || p.ticked) && (p.mail === undefined || /^\S+@\S+\.\S+$/.test(p.mail));
const FRESH = 90_000; // a spoken yes counts only for a question asked this recently

interface Reply { text: string; more?: ReactNode; bad?: boolean; busy?: boolean }
interface Pending { title: string; say: string; field?: string; text: string; list?: string[]; tick?: string; ticked?: boolean; mail?: string; yes: string; at: number; run: (p: Pending) => Promise<string> }
type Props = { w: StepProps["w"]; ws: Workspace; listen: ListeningApi; step: string; go: (s: string) => void; steps: (readonly [string, string])[] };

/** The doctor's voice assistant. It answers in text, and with a short spoken line. Everything it can do also has a button on the page. */
export function Drishti({ w, ws, listen, step, go, steps }: Props) {
  const { me, creditOut } = useMe();
  const connection = useConnection();
  const [reply, setReply] = useState<Reply | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const [saving, setSaving] = useState(false);
  const [help, setHelp] = useState(false);
  const [called, setCalled] = useState(0); // when the name alone was heard
  useEffect(() => {
    if (!called) return;
    const t = setTimeout(() => setCalled(0), 12_000);
    return () => clearTimeout(t);
  }, [called]);
  const [voice, setVoice] = useState(true);
  const on = me.features.drishti, { awake } = listen;
  const noSpeech = creditOut === "all" || creditOut === "speech";

  // Commands arrive from outside React, so they read the newest state from here.
  const now = useRef({ w, ws, listen, step, go, voice, pending, connection, noSpeech });
  useEffect(() => { now.current = { w, ws, listen, step, go, voice, pending, connection, noSpeech }; });
  useEffect(() => { setVoice(localStorage.getItem("gpai:drishti-voice") !== "off"); return quiet; }, []);
  const chooseVoice = useCallback((v: boolean) => { setVoice(v); now.current.voice = v; localStorage.setItem("gpai:drishti-voice", v ? "on" : "off"); if (!v) quiet(); }, []);

  /** Speech is only the short line. Nothing is spoken while the patient is answering questions. */
  const voiceOut = useCallback((text: string) => {
    const n = now.current;
    if (n.voice && !n.ws.encounter.question_mode) speak(text, n.connection === "offline" || n.noSpeech, n.listen.hush);
  }, []);
  const tell = useCallback((text: string, more?: ReactNode, bad = false) => { setReply({ text, more, bad }); voiceOut(text); }, [voiceOut]);
  const offer = useCallback((p: Omit<Pending, "at">) => { const next = { ...p, at: Date.now() }; now.current.pending = next; setPending(next); setReply(null); voiceOut(p.say); }, [voiceOut]);
  const drop = useCallback(() => { now.current.pending = null; setPending(null); }, []);
  const confirm = useCallback(async (p: Pending) => {
    drop(); setSaving(true); setReply({ text: "Saving", busy: true });
    try { tell(await p.run(p)); } catch (e) {
      tell("That was not saved.", errorText(e), true); }
    setSaving(false);
  }, [drop, tell]);

  const obey = useCallback(async (c: Command, late: boolean) => {
    const n = now.current, { w, listen } = n, id = n.ws.encounter.id;
    const quick = ["stop_asking", "mute", "no", "off"].includes(c.name);
    if (late && !quick) { if (c.name !== "unknown") tell("That command reached me late, so I did not do it. Please say it again.", `Heard: ${c.said}`, true); return; }
    // The name alone changes nothing: what is open stays open, and nothing is spoken, because the doctor is about to speak and the microphone must hear it.
    if (c.name === "wake") { setCalled(Date.now()); return; }
    setCalled(0);
    if (!STAYS.has(c.name)) { ask("close-summary"); setHelp(false); }
    const draft = n.ws.encounter.status === "draft";
    const label = (k: string) => steps.find(([s]) => s === k)?.[1] ?? k;
    const visit = (k: string) => { if (now.current.step !== k) n.go(k); };
    const wait = (text: string) => setReply({ text, busy: true });
    const there = (k: string, thing: string) => (now.current.step === k ? `${thing} is on your screen.` : `${thing} is ready on the ${label(k)} page.`);
    const free = ["open", "next", "back", "patient_summary", "finish", "mute", "unmute", "yes", "no", "help", "off", "close", "unknown", "stop_asking", "reminder", "reopen", "print", "whats_left"];
    if (!draft && !free.includes(c.name)) return tell("This consultation is in review, so I cannot change it.", "To change something, choose Return to draft on the Sign off page.");
    try {
      switch (c.name) {
        case "close": ask("close-summary"); ask("close-reports"); setHelp(false); return tell("Closed.");
        case "unknown": return tell("I did not understand that command.", `Heard: ${c.said}. Say “Drishti, help” to see what I can do.`);
        case "help": setHelp(true); return tell("The commands are on your screen.");
        case "mute": chooseVoice(false); return setReply({ text: "My voice is off. I answer in text only." });
        case "unmute": chooseVoice(true); return tell("My voice is on.");
        case "off": quiet(); listen.sleep(); drop(); return setReply({ text: listen.mic === "on" ? "Drishti is off. The recording goes on." : "Drishti is off, and so is the microphone." });
        case "no": { const had = !!n.pending; drop(); return tell(had ? "Cancelled. Nothing was saved." : "All right."); }
        case "yes": {
          if (!n.pending) return tell("There is nothing to confirm.");
          if (Date.now() - n.pending.at > FRESH) return tell("Please check it, then press Save.");
          if (!complete(n.pending)) return tell("Please complete this on your screen first.");
          return confirm(n.pending);
        }
        case "open": if (!c.arg) { listen.attend(); return tell("Which page?", `Say, for example, “medicines”. The pages are: ${steps.map(([, l]) => l).join(", ")}.`); } visit(c.arg); return setReply({ text: `${label(c.arg)} page.` }); // seen at once, so nothing is said and the next command can follow
        case "next": case "back": {
          const to = steps[steps.findIndex(([k]) => k === n.step) + (c.name === "next" ? 1 : -1)];
          if (!to) return tell(c.name === "next" ? "This is the last page." : "This is the first page.");
          n.go(to[0]); return setReply({ text: `${to[1]} page.` });
        }
        case "show_suggestions": ask("show-suggestions"); window.scrollTo({ top: 0 }); return tell(listen.data?.suggestions || listen.mic === "on" ? "The suggestions are on your screen." : "There are no suggestions yet.");
        case "hide_suggestions": ask("hide-suggestions"); return tell("The suggestions are hidden.");
        case "suggest_questions": {
          visit("history");
          if (!w.values!.complaint.trim()) return tell("I need the chief complaint first.", "Say, for example: “Drishti, complaint is fever for three days.”");
          wait("Looking for missing questions. This can take up to a minute.");
          await w.act("/questions/suggest", { method: "POST" });
          return tell(now.current.step === "history" ? "The questions are on your screen." : "The questions are ready on the History page.");
        }
        case "ask_patient": {
          if (!me.features.continuous_questions) return tell("Questions by the AI are switched off.");
          const topics = n.ws.interview_topics;
          return offer({ title: "Let the AI ask the patient", say: "Shall I start asking the patient?", text: "", yes: "Start asking",
            list: [`Topics: ${topics.map((t) => t.label).join(", ")}`, "You will not see each question before it is asked. To stop, say “Drishti, stop asking”, or press the stop button."],
            run: async () => { now.current.ws = await w.act("/interview", { body: { topics: topics.map((t) => t.key) } }); return "The questions have started."; } });
        }
        case "stop_asking":
          if (!n.ws.encounter.question_mode) return tell("No questions are being asked now.");
          { const next = await w.act("/question-mode", { body: { on: false } }); now.current.ws = next; }
          return tell("I stopped the questions.", "The replies are on the History page. Please review them.");
        case "start_recording":
          if (listen.mic === "on") return tell("The recording is already on.");
          ask("microphone"); return tell("Please confirm that the patient agreed.");
        case "stop_recording":
          if (listen.mic !== "on") return tell("Nothing is being recorded now.");
          listen.stop(); return tell("The recording has stopped.", "I am writing the summary. I still listen for commands, but nothing is recorded.");
        case "summarise":
          if (listen.mic !== "off") return tell("I write the summary when the recording stops.", "Say “Drishti, stop recording”.");
          if (!listen.data?.recordings.some((r) => r.parts.some((p) => p.text))) return tell("There is no conversation to summarise yet.");
          wait("Writing the summary. This can take up to a minute.");
          await listen.summarise(); window.scrollTo({ top: 0 }); return tell("The summary is on your screen.");
        case "patient_summary": ask("summary"); return tell("The medical history is on your screen.");
        case "review_case": {
          visit("assessment");
          if (!w.values!.complaint.trim()) return tell("I need the chief complaint first.", "Say, for example: “Drishti, complaint is fever for three days.”");
          wait("Reviewing the case. This can take up to a minute.");
          const next = await w.act("/reasoning", { method: "POST" });
          if (next.ai.reasoning?.status === "failed") return tell("The analysis did not finish.", next.ai.reasoning.error, true);
          return tell(there("assessment", "The analysis"));
        }
        case "analyse_reports": {
          visit("tests");
          if (!me.features.report_reading) return tell("Reading of reports is switched off.");
          const docs = n.ws.documents;
          if (!docs.length) return tell("No reports have been added yet.", "Add a file, or say “Drishti, take a photo”.");
          const can = docs.filter((d) => d.analysis_status !== "done" && (d.mime === "application/pdf" || me.pictures_to_ai));
          let failed = "";
          for (const [i, d] of can.entries()) {
            wait(`Reading report ${i + 1} of ${can.length}. This can take up to a minute each.`);
            try { await api(`/documents/${d.id}/read`, { method: "POST" }); } catch (e) { failed = errorText(e); }
          }
          const next = await w.refresh(), read = next.documents.filter((d) => d.analysis), left = next.documents.length - read.length;
          const more = <ul className="dots">{read.map((d) => <li key={d.id}><strong>{d.filename}</strong><br />{d.analysis!.summary}{d.analysis!.findings.filter((f) => f.importance === "urgent").map((f, i) => <span key={i}><br /><strong>Urgent: {f.text}</strong></span>)}</li>)}
            {left > 0 && <li>{left === 1 ? "1 report was" : `${left} reports were`} not read. {failed || (me.pictures_to_ai ? "" : "Photos and scans are not sent to the AI.")}</li>}</ul>;
          return tell(read.length ? "The report results are on your screen." : "The reports could not be read.", more, !read.length);
        }
        case "check_medicines":
          visit("medicines");
          if (!n.ws.orders.length) return tell("There is no medicine in the prescription yet.");
          wait("Checking the medicines"); await w.act("/medication-check", { method: "POST" });
          return tell("The medicine check is on your screen.");
        case "find_medicines": case "prescribe": {
          visit("medicines");
          if (!me.features.spoken_medicines) return tell("Medicines from speech are switched off.");
          wait("Filling in the medicine");
          await listen.findMedicines(c.name === "find_medicines");
          const next = await w.refresh(), k = next.heard_medicines.length;
          if (!k) return tell("I have not found a clear medicine yet.", "It can still appear in a few seconds. You can also type it on this page.");
          return tell(k === 1 ? "The medicine is on your screen. Please check it." : "The medicines are on your screen. Please check them.", "To add to the prescription, say “Drishti, save the medicines”.");
        }
        case "values": {
          const next = await w.refresh();
          if (!Object.keys(next.heard_waiting).length) return tell("I did not catch a value.", `Heard: ${c.said}`);
          return tell("The values are on your screen. Please check them.", "To save, say “Drishti, save the values”.");
        }
        case "save_values": {
          const heard = (await w.refresh()).heard_waiting;
          const list = (Object.keys(VITALS) as VitalKey[]).flatMap((k) => (heard[k] ? [{ k, ...heard[k] }] : []));
          if (!list.length) return tell("There are no values to save.");
          return offer({ title: "Save these values?", say: "Shall I save these values?", text: "", yes: "Save", list: list.map((v) => `${VITALS[v.k].label}: ${v.value} ${VITALS[v.k].unit}`),
            run: async () => { await w.act("/vitals", { method: "PUT", body: { values: Object.fromEntries(list.map((v) => [v.k, v.value])), heard: list.map((v) => v.id) } }); return "The values are saved."; } });
        }
        case "save_medicines": {
          const list = (await w.refresh()).heard_medicines;
          if (!list.length) return tell("There are no medicines to save.");
          visit("medicines");
          return offer({ title: "Add to the prescription?", say: "Shall I add this to the prescription?", text: "", yes: "Add",
            list: list.map((m) => `${m.drug} ${m.strength}. ${details(m)}${m.check.includes("drug") ? ". Check the name, it was hard to hear" : ""}${missing(m).length && !m.changes ? `. Not clearly said: ${missing(m).map((k) => SAID[k]).join(", ")}` : ""}`),
            run: async () => { await w.act("/heard-medicines/save", { body: { items: list.map((m) => ({ id: m.id, rev: m.rev, order: fieldsOf(m) })) } }); return "Added to the prescription."; } });
        }
        case "write": {
          const field = (c.arg || BY_STEP[n.step] || "history") as TextField, [name, place] = FIELD[field];
          visit(place);
          return offer({ title: `Add to ${name}?`, say: "Shall I save this text?", field, text: c.text, yes: "Save",
            run: async ({ text }) => {
              const before = now.current.w.values![field].trim();
              if (text.trim()) w.setField(field, [before, text.trim()].filter(Boolean).join(field === "complaint" ? ", " : "\n") as CaseFields[TextField]);
              try { await w.save(); } catch { return "The text is on the page, but not saved yet."; } // the page keeps trying
              return "Saved.";
            } });
        }
        case "whats_left": {
          const left = forgotten(n.ws, w.values!, me.features);
          if (!draft) return tell(n.ws.note_blockers.length ? "This is what is left." : "Only finalizing is left.", <ul className="dots">{n.ws.note_blockers.map((b) => <li key={b}>{b}</li>)}</ul>);
          return left.length ? tell("This is what is left. It is on your screen.", <ul className="dots">{left.map((t) => <li key={t.key}>{t.text}. Say “{t.say}”.</li>)}</ul>) : tell("I see nothing that you forgot.");
        }
        case "reopen":
          if (n.ws.encounter.status !== "under_review") return tell(draft ? "This consultation is already a draft." : "A finished consultation is changed with the Amend button.");
          return offer({ title: "Return to draft?", say: "Shall I return this to draft?", text: "", yes: "Return to draft", list: ["The fields open again. The note must be prepared and approved again."], run: async () => { await w.act("/reopen", { method: "POST" }); return "The consultation is a draft again."; } });
        case "print":
          visit("signoff");
          return tell(n.ws.encounter.status === "finalized" ? "Please use the print buttons on your screen." : "Printing is possible after you finalize.");
        case "photo": case "phone_camera": {
          const what = c.name === "photo" ? "camera" : "phone", here = n.step === "tests";
          visit("tests");
          setTimeout(() => ask(what), here ? 0 : 400); // the page must be there first
          return tell(what === "phone" ? "Please scan the code with your phone." : "The camera is on your screen.", what === "camera" ? "Say “Drishti, take the photo” or press the button." : undefined);
        }
        case "add_report": visit("tests"); return tell("Please choose the file with the Add a file button.", "A browser opens files only when you press the button yourself. I read each report as soon as it is added.");
        case "reminder": {
          if (c.arg === "none") {
            if (n.ws.encounter.status === "finalized" || !n.ws.encounter.reminder_channel) return tell("No reminder is waiting here.");
            await w.act("/reminder-plan", { method: "PUT", body: { channel: null } }); return tell("The reminder is cancelled.");
          }
          if (n.ws.encounter.status === "finalized") { visit("signoff"); return tell("Please choose the reminder on this page."); }
          await w.save();
          const next = await w.refresh(), all = next.reminder_options;
          if (!next.encounter.follow_up_date) { listen.attend(); visit("plan"); return tell("When is the next appointment?", "Say, for example, “in two weeks” or “on 15 January”. After that, ask me for the reminder again."); }
          const shown = <ul className="dots">{all.map((o) => <li key={o.channel}><strong>{CHANNELS[o.channel]}</strong>: {o.problem || `${o.to || "no address saved"}, ${o.allowed ? "the patient agreed" : "the patient has not agreed yet"}`}</li>)}</ul>;
          const usable = all.filter((o) => !o.problem);
          const asked = all.find((o) => o.channel === c.arg);
          const instead = asked?.problem ? `${CHANNELS[asked.channel]} is not ready.` : "";
          const one = (instead ? undefined : asked) ?? usable.find((o) => o.preferred) ?? usable[0];
          if (!one) return tell("The reminder could not be set up. The reason is on your screen.", shown, true);
          const ch: Channel = one.channel;
          return offer({ title: `Reminder by ${CHANNELS[ch].toLowerCase()}?`, say: one.to && one.allowed ? `${instead} Shall I set up a reminder by ${CHANNELS[ch].toLowerCase()}?`.trim() : "Please complete this on your screen.", text: "", yes: "Set up",
            list: [...(instead ? [asked!.problem] : []), one.to ? `To ${one.to}` : "No email address is saved for this patient. Please type it.", `Next appointment: ${day(next.encounter.follow_up_date)}. The reminder goes out at 10 am the day before, without medical details.`, "I schedule it when you finalize the consultation."],
            ...(one.allowed ? {} : { tick: `The patient agrees to reminders by ${CHANNELS[ch].toLowerCase()}.`, ticked: false }), ...(one.to ? {} : { mail: "" }),
            run: async (p) => { await w.act("/reminder-plan", { method: "PUT", body: { channel: ch, agreed: !!p.ticked, email: p.mail ?? "" } }); return "The reminder is ready. I schedule it when you finalize."; } });
        }
        case "follow_up": {
          if (!c.arg) { visit("plan"); listen.attend(); return tell("When is the next appointment?", "Say, for example, “in two weeks” or “on 15 January”."); }
          const date = today(Number(c.arg));
          visit("plan");
          return offer({ title: "Set the next appointment?", say: "Shall I set this appointment?", text: "", yes: "Save", list: [day(date)], run: async () => { w.setField("follow_up_date", date); try { await w.save(); } catch { return "The date is on the page, but not saved yet."; } return "The next appointment is saved."; } });
        }
        case "prepare_note": {
          visit("signoff");
          await w.save();
          const next = await w.refresh(), recording = listen.mic === "on";
          const blockers = next.blockers.filter((b) => !(recording && b.startsWith("Stop the recording"))); // that is done below
          const left = forgotten(next, w.values!, me.features);
          if (blockers.length) return tell("Something is still missing. It is on your screen.", <ul className="dots">{blockers.map((b) => <li key={b}>{b}</li>)}</ul>);
          return offer({ title: "Prepare the note?", say: left.length ? "You may have forgotten something. Shall I still prepare the note?" : "Shall I prepare the note?", text: "", yes: "Prepare", list: [...(listen.mic === "on" ? ["The recording stops first."] : []), ...(left.length ? [`You may have forgotten: ${left.map((t) => t.text.toLowerCase()).join("; ")}.`] : []), "Your fields are then locked for review. You can return to draft."],
            run: async () => { if (now.current.listen.mic === "on") await listen.stop(); await w.act("/review", { method: "POST" }); return "The note is on your screen. Please read and approve it."; } });
        }
        case "finish": {
          visit("signoff");
          const { encounter, note_blockers } = n.ws;
          if (encounter.status === "draft") return tell("First the note must be prepared.", "Say “Drishti, prepare the note”. After you approve it, you finalize with the button.");
          return tell("Please finish with the button on your screen.", note_blockers.length ? <ul className="dots">{note_blockers.map((b) => <li key={b}>{b}</li>)}</ul> : "Approving and finalizing need your own press, so I do not do them by voice.");
        }
      }
    } catch (e) { tell("That did not work.", errorText(e), true); }
  }, [chooseVoice, confirm, drop, me, offer, steps, tell]);
  const { heed } = listen;
  useEffect(() => { heed.current = obey; return () => { heed.current = () => {}; }; }, [heed, obey]);

  // When Drishti starts, it says so once, and gets the sentence that it needs when the internet is gone.
  const was = useRef(false), inUse = useRef(false);
  useEffect(() => {
    if (awake && !was.current) { inUse.current = true; tell("Drishti is on, and ready for your service.", "Say “Drishti” and then what you need, for example “Drishti, help”."); prepare(LOST).catch(() => {}); }
    was.current = awake;
  }, [awake, tell]);
  const { sleep, mic } = listen, finalized = ws.encounter.status === "finalized";
  useEffect(() => {
    if (!finalized || !awake) return;
    const { ws, listen } = now.current, planned = ws.encounter.reminder_channel;
    const made = ws.messages.some((m) => m.channel === planned && ["scheduled", "sending", "sent"].includes(m.status));
    if (listen.mic === "on") listen.stop();
    sleep(); drop();
    const missed = !!planned && !made;
    tell(missed ? "The consultation is finished, but the reminder was not set up. Drishti is off." : planned ? "The consultation is finished, and the reminder is scheduled. Drishti is off." : "The consultation is finished. Drishti is off.",
      `${missed ? `${ws.reminder_options.find((o) => o.channel === planned)?.problem || "Check the date, the address and the permission of the patient."} You can set it up on this page. ` : ""}I come on again when you start the next consultation.`, missed);
  }, [awake, drop, finalized, sleep, tell]);
  const toast = useToast(), toastRef = useRef(toast);
  useEffect(() => { toastRef.current = toast; });
  useEffect(() => () => { if (was.current) toastRef.current("Drishti is off. It comes on again when you open a consultation."); }, []);

  // The connection is tested all the time, so that a failure is noticed before the doctor needs it.
  useEffect(() => {
    if (!on) return;
    const timer = setInterval(() => { api("/health", { quiet: true }).catch(() => {}); }, connection ? 6000 : 20_000);
    return () => clearInterval(timer);
  }, [connection, on]);

  const unsent = listen.unsent > 0 && !!listen.error;
  const problems: [key: string, say: string, text: string][] = [];
  if (connection === "offline") problems.push(["offline", LOST, `The connection to GP-AI is lost. ${mic === "on" ? "The recording goes on and is kept in this window" : "What you typed is kept in this window"}, so please do not close it. I try again by myself.`]);
  else if (connection === "storage") problems.push(["storage", "The data could not be stored.", "GP-AI could not store the last change. The disk of the computer that runs it may be full. Tell the person who runs GP-AI, and keep this window open."]);
  else {
    if (w.state === "failed") problems.push(["save", "Your last change is not saved yet.", `Your last change is not saved yet. ${w.error}`]);
    if (unsent) problems.push(["unsent", "Part of the recording is not saved yet.", `Part of the recording is not saved yet, and is kept in this window. ${listen.unsent} waiting.`]);
  }
  if (listen.lost) problems.push(["mic", "The microphone has stopped.", `${listen.lost} Voice commands and recording have stopped. Connect it, then turn on the microphone again.`]);
  if (noSpeech && (awake || mic === "on")) problems.push(["credit", "The AI credit is used up. Please use the buttons.", "The AI credit is used up, so I cannot hear commands. Every step also works with the buttons, and the recording is still saved."]);
  else if (listen.stuck) problems.push(["speech", "Speech is not turned into text now. The recording is safe.", "Some speech could not be turned into text, so I may have missed a command. The sound is saved, and I try again every half minute."]);
  else if (awake && listen.hearError && !connection) problems.push(["hear", "I could not hear that. Please say it again.", `I could not understand the last words. ${listen.hearError}`]);
  const keys = problems.map(([k]) => k).join();
  const told = useRef(new Set<string>());
  const list = useRef(problems);
  useEffect(() => { list.current = problems; });
  useEffect(() => {
    if (!on) return;
    const t = setTimeout(() => { // a failure of a moment is not worth a word
      const active = new Set(keys.split(",").filter(Boolean));
      const fresh = list.current.filter(([k]) => !told.current.has(k));
      const mended = [...told.current].filter((k) => !active.has(k) && ["offline", "storage", "save", "unsent", "speech"].includes(k));
      told.current = active;
      if (!inUse.current && !awake) return;
      if (fresh.length) voiceOut(fresh[0][1]);
      else if (mended.length && !active.size) tell(mended.includes("offline") ? "The connection is back." : mended.includes("speech") ? "Speech is turned into text again." : "Everything is saved again.");
    }, 1500);
    return () => clearTimeout(t);
  }, [awake, keys, on, tell, voiceOut]);

  // One forgotten step at a time, only for pages already passed. On the last page, all of them, and once by voice.
  const at = steps.findIndex(([k]) => k === step), last = at === steps.length - 1;
  const left = on && awake && w.values ? forgotten(ws, w.values, me.features) : [];
  const tips = left.filter((t) => t.at < at || last).slice(0, last ? undefined : 1);
  const nudged = useRef(false), some = last && tips.length > 0 && !pending && !reply?.busy;
  useEffect(() => {
    if (!some || nudged.current) return;
    const t = setTimeout(() => { nudged.current = true; voiceOut("You may have forgotten something. It is on your screen."); }, 4000);
    return () => clearTimeout(t);
  }, [some, voiceOut]);

  if (!on || ws.encounter.question_mode) return null;
  const starting = !awake && ws.encounter.status === "draft" && mic === "off";
  const offerOn = !awake && mic === "on" && !noSpeech && !listen.data?.speech_off;
  if (!awake && !problems.length && !reply && !pending && !offerOn && !starting) return null;
  const change = (part: Partial<Pending>) => { const next = { ...pending!, ...part }; now.current.pending = next; setPending(next); };
  const close = !pending && !help && !awake && reply;
  return <aside className="drishti stack tight" aria-label="Drishti, voice assistant">
    <div className="row between" style={{ flexWrap: "nowrap" }}>
      <p className="row" style={{ gap: 6 }}><strong>Drishti</strong><span className="muted small">{!awake ? "Off" : mic === "on" ? "Listening for commands, and recording" : "Listening for commands. Not recording."}</span></p>
      <div className="row" style={{ gap: 0, flexWrap: "nowrap" }}>
        <button className="icon-btn" aria-label={voice ? "Turn the voice of Drishti off" : "Turn the voice of Drishti on"} title={voice ? "Voice is on" : "Voice is off, text only"} onClick={() => chooseVoice(!voice)}>{voice ? <Volume2 size={19} /> : <VolumeX size={19} />}</button>
        <button className="icon-btn" aria-label="Commands" title="Commands" aria-expanded={help} onClick={() => setHelp(!help)}><CircleHelp size={19} /></button>
        {awake && <button className="icon-btn" aria-label="Turn Drishti off" title="Turn Drishti off" onClick={() => obey({ name: "off", arg: "", text: "", said: "" }, false)}><Power size={19} /></button>}
        {close && <button className="icon-btn" aria-label="Close" onClick={() => setReply(null)}><X size={19} /></button>}
      </div>
    </div>
    {problems.map(([k, , text]) => <p key={k} className="problem small" role="alert"><AlertTriangle size={16} aria-hidden />{text}</p>)}
    {called > 0 && awake && <p className="row small" style={{ gap: 7, color: "var(--pen)" }} role="status"><Mic size={16} aria-hidden /><strong>I am listening. Say what you need.</strong></p>}
    {reply && !pending && <div role="status" className="stack tight reply"><p className={reply.bad ? "row bad" : "row"} style={{ gap: 7, flexWrap: "nowrap" }}>{reply.busy && <Spinner size={16} />}<strong>{reply.text}</strong></p>{reply.more && <div className="small">{reply.more}</div>}</div>}
    {pending && <form className="stack tight reply" onSubmit={(e) => { e.preventDefault(); confirm(pending); }}>
      <p role="status"><strong>{pending.title}</strong></p>
      {pending.field ? <textarea className="input" aria-label={pending.title} maxLength={pending.field === "complaint" ? 400 : 5000} value={pending.text} onChange={(e) => change({ text: e.target.value })} />
        : <ul className="dots small">{pending.list!.map((t, i) => <li key={i}>{t}</li>)}</ul>}
      {pending.mail !== undefined && <input className="input" type="email" required aria-label="Email address of the patient" placeholder="Email address" value={pending.mail} onChange={(e) => change({ mail: e.target.value })} />}
      {pending.tick && <Checkbox checked={!!pending.ticked} onChange={(v) => change({ ticked: v })}>{pending.tick}</Checkbox>}
      <div className="row"><Button small type="submit" kind="primary" busy={saving} disabled={!complete(pending)} icon={<Check size={16} aria-hidden />}>{pending.yes}</Button><Button small onClick={() => { drop(); setReply({ text: "Cancelled. Nothing was saved." }); }}>Cancel</Button><span className="muted small">or say “Drishti, yes” or “Drishti, cancel”</span></div>
    </form>}
    {tips.length > 0 && !pending && !help && <div className="tips small"><strong>{last ? "You may have forgotten" : "Did you forget this?"}</strong><ul className="dots">{tips.map((t) => <li key={t.key}>{t.text}. Say “Drishti, {t.say}”.</li>)}</ul></div>}
    {starting && !problems.length && !reply && <div className="stack tight">{noSpeech || me.speech_off ? <p className="small">Drishti cannot come on now. {me.speech_off || "The AI credit is used up."} Every step works with the buttons.</p>
      : <><p className="small">Drishti comes on as soon as you confirm that the patient agreed.</p><div><Button small kind="primary" icon={<Mic size={16} aria-hidden />} onClick={() => ask("microphone")}>Turn on Drishti</Button></div></>}</div>}
    {help && <div className="help small stack tight" tabIndex={0} role="region" aria-label="Commands"><p>Say “Drishti” first, then for example:</p><dl className="stack tight">{COMMANDS.map(([t, all]) => <div key={t}><dt><strong>{t}</strong></dt><dd>{all.join("; ")}</dd></div>)}</dl></div>}
    {offerOn && <div><Button small icon={<Mic size={16} aria-hidden />} onClick={() => listen.wake(true)}>Turn on voice commands</Button></div>}
  </aside>;
}
