"""Offline demonstration assistant.

Not an AI model. It matches complaints to a small, hand-written pack so the full workflow can be used and
tested without an API key. It covers a few common presentations and says so when it has nothing to offer.
The interface always labels its output as demonstration content.
"""
import re

from ..clinical.textmatch import affirmed, clauses, mentioned
from ..clinical.dictation import without_ai
from ..clinical.labs import parse
from .schemas import (CheckOutput, Consideration, ConversationOutput, Differential, HistoryOutput, ListenOutput, MedicinesOutput, PatientHistoryOutput, Point,
                      ProposedQuestion, ReasoningOutput, ReportFinding, ReportOutput, VisitSummary)

FEVER, COUGH = r"fever\w*|febrile|pyrexia", r"cough\w*"
BREATH = r"breathless\w*|short(?:ness)? of breath|dyspn(?:o)?ea|breathing"

# complaint pattern -> [(already covered if this is mentioned, question, reason)]
QUESTIONS = [
    (FEVER, [
        (r"\d{2,3}(?:\.\d)?\s*°?\s*[cf]\b|highest|maximum temp", "What was your highest temperature at home?", "Shows how severe the fever has been."),
        (r"chills|rigors?|evening|intermittent|continuous", "Does the fever come and go, and do you get chills or shivering?", "The pattern can point towards malaria, urinary or other bacterial infection."),
        (r"travel\w*", "Have you travelled in the last month?", "Travel changes which infections are likely."),
        (r"sick contact|contact with|family member|similar (?:illness|symptoms)", "Is anyone around you ill with similar symptoms?", "Supports a contagious cause."),
        (r"rash", "Have you noticed any rash or unusual bruising?", "A rash can suggest dengue or a serious infection."),
        (r"urin\w*|dysuria|burning", "Any burning or pain when passing urine?", "Checks for a urinary source of fever."),
    ]),
    (COUGH, [
        (r"sputum|phlegm|productive|dry cough", "Do you bring up phlegm, and what colour is it?", "Helps separate types of chest infection."),
        (r"blood|ha?emoptysis", "Have you coughed up any blood?", "Coughing blood needs prompt assessment."),
        (BREATH, "Do you feel short of breath, at rest or when walking?", "Shows how much breathing is affected."),
        (r"tb\b|tubercul\w*", "Have you ever had TB, or lived with someone who had it?", "Exposure raises the chance of tuberculosis."),
        (r"weight loss|night sweats", "Have you lost weight or had night sweats?", "These raise concern for tuberculosis or other chronic disease."),
        (r"smok\w*|tobacco", "Do you smoke or use tobacco?", "Smoking changes the risk of lung disease."),
        (r"chest pain", "Do you have any chest pain when you breathe or cough?", "Can suggest pleurisy or pneumonia."),
    ]),
    (r"chest (?:pain|tightness|pressure|heaviness|discomfort)", [
        (r"radiat\w*|left arm|jaw", "Does the pain spread to your arm, jaw or back?", "Spread raises concern for a heart cause."),
        (r"exert\w*|walking|climbing", "Does it come on with walking or climbing stairs?", "Pain on exertion suggests angina."),
        (r"sweat\w*|nausea", "Did you sweat or feel sick when it started?", "These often accompany a heart attack."),
        (r"minutes|hours|lasts?", "How long does each episode last?", "Duration helps separate causes."),
        (r"family history", "Has anyone in your family had heart disease at a young age?", "Family history adds to heart risk."),
    ]),
    (r"abdom\w*|stomach|belly|epigastric", [
        (r"upper|lower|left|right|epigastric|around the navel", "Where exactly is the pain?", "Location narrows the likely cause."),
        (r"vomit\w*|nausea", "Have you been vomiting or feeling sick?", "Helps assess obstruction, infection and dehydration."),
        (r"stool|motion|diarrh\w*|constipat\w*", "Have your bowel motions changed?", "Points towards a bowel cause."),
        (r"meal|food|eating", "Is it better or worse after eating?", "Links pain to the stomach, gallbladder or pancreas."),
        (r"period|lmp|pregnan\w*", "Could you be pregnant, and when was your last period?", "Pregnancy must be considered before tests and treatment."),
    ]),
    (r"headache|migraine", [
        (r"sudden|gradual", "Did the headache start suddenly or build up?", "A sudden severe headache needs urgent assessment."),
        (r"vision|visual|blurr\w*", "Any change in your vision?", "Can suggest raised pressure or migraine."),
        (r"neck stiffness|stiff neck", "Is your neck stiff or painful to bend?", "Checks for meningitis."),
        (r"weakness|numb\w*", "Any weakness or numbness anywhere?", "Checks for a neurological cause."),
        (r"vomit\w*|nausea|light", "Do light or noise bother you, or do you feel sick?", "Typical features of migraine."),
    ]),
    (r"diarrh\w*|loose (?:motions?|stools?)", [
        (r"times|per day|episodes", "How many loose motions have you had today?", "Shows severity and dehydration risk."),
        (r"blood|mucus", "Is there any blood or mucus in the stool?", "Suggests an invasive infection or inflammation."),
        (r"urine|thirst|dehydrat\w*", "Are you passing less urine or feeling very thirsty?", "Signs of dehydration."),
        (r"outside food|water|ate", "Did you eat or drink anything unusual before this started?", "Helps identify a food or water source."),
    ]),
    (r"urin\w*|dysuria", [
        (r"frequen\w*|urgen\w*", "Are you passing urine more often or urgently?", "Typical of a lower urinary infection."),
        (r"flank|back pain|loin", "Do you have pain in your side or back?", "Suggests the kidneys may be involved."),
        (r"blood|ha?ematuria", "Have you seen blood in your urine?", "Needs follow-up even if it settles."),
    ]),
]
GENERAL = [
    (r"gradual|sudden|worse|better|improv\w*|progress\w*", "Is it getting better, worse or staying the same?", "Progress over time guides urgency."),
    (r"medicine|tablet|paracetamol|treatment|took|taken", "Have you taken any medicine for this, and did it help?", "Avoids duplication and shows response."),
    (r"diabet\w*|hypertens\w*|asthma|thyroid|past history", "Do you have any long-term conditions such as diabetes, blood pressure or asthma?", "Changes risk and treatment choices."),
]

# required patterns, condition, rationale, supporting patterns, missing [(pattern, label)], keep only if duration of at least N days
CONDITIONS = [
    ([COUGH], "Community-acquired pneumonia", "Cough with fever, breathlessness or chest signs can reflect infection of the lung.",
     [FEVER, r"crackles?|crepitations?|crepts|bronchial breath\w*", BREATH, r"productive|sputum|phlegm"],
     [("spo2", "Oxygen saturation"), ("resp_rate", "Respiratory rate"), (r"x[- ]?ray|chest imaging", "Chest imaging")], 0),
    ([COUGH], "Viral lower respiratory infection", "A short illness with cough and fever is often viral.",
     [FEVER, r"sore throat|runny nose|cold|body ache|myalgia"], [(r"contact|family", "Sick contacts"), ("temperature", "Measured temperature")], 0),
    ([COUGH, FEVER], "COVID-19 or influenza", "Possible with cough and fever, depending on what is circulating locally.",
     [FEVER, r"body ache|myalgia", BREATH], [(r"vaccin\w*", "Vaccination history"), (r"contact", "Recent exposure")], 0),
    ([COUGH], "Pulmonary tuberculosis", "Consider in India when cough lasts two weeks or more, or with exposure, weight loss or blood in sputum.",
     [r"weight loss|night sweats", r"tb\b|tubercul\w*", r"ha?emoptysis|blood"],
     [("duration", "Whether cough has lasted two weeks or more"), (r"tb\b|tubercul\w*", "TB exposure"), (r"weight", "Weight loss or night sweats")], 0),
    ([FEVER], "Dengue", "Consider with acute fever, especially in season or with body aches, rash or bleeding.",
     [r"body ache|myalgia|joint pain", r"rash", r"headache|retro-?orbital"], [(r"platelet|cbc", "Blood count"), (r"mosquito|season|outbreak", "Local dengue activity"), (r"bleed\w*", "Any bleeding")], 0),
    ([FEVER], "Malaria", "Consider with fever and chills, or after travel to an area with malaria.",
     [r"chills|rigors?", r"travel\w*"], [(r"travel\w*", "Travel history"), (r"smear|malaria test|rdt", "Malaria test")], 0),
    ([FEVER], "Enteric fever", "Consider when fever persists for several days with abdominal symptoms.",
     [r"abdom\w*|stomach", r"constipat\w*|diarrh\w*", r"headache"], [(r"culture", "Blood culture"), (r"water|outside food", "Food and water exposure")], 4),
    ([r"chest (?:pain|tightness|pressure|heaviness|discomfort)"], "Acute coronary syndrome", "Must be considered early in anyone with chest pain.",
     [r"sweat\w*", r"radiat\w*|left arm|jaw", r"diabet\w*|hypertens\w*|smok\w*"], [(r"ecg|electrocardiogram", "ECG"), (r"exert\w*", "Relation to exertion")], 0),
    ([r"chest (?:pain|tightness|pressure|heaviness|discomfort)"], "Musculoskeletal chest pain", "Possible when pain is localised and changes with movement or touch, after serious causes are considered.",
     [r"tender\w*", r"movement|lifting"], [(r"tender\w*", "Chest wall tenderness"), (r"ecg", "ECG")], 0),
    ([r"diarrh\w*|loose (?:motions?|stools?)"], "Acute gastroenteritis", "Loose motions with or without vomiting are commonly infective.",
     [r"vomit\w*", FEVER, r"outside food|water"], [(r"dehydrat\w*|urine|thirst", "Hydration status"), (r"blood|mucus", "Blood or mucus in stool")], 0),
    ([r"burning (?:urination|micturition)|dysuria|pain\w* urin\w*|urinary"], "Urinary tract infection", "Burning or frequent urination suggests a lower urinary infection.",
     [r"frequen\w*|urgen\w*", FEVER, r"flank|loin"], [(r"flank|loin|back pain", "Flank pain"), (r"pregnan\w*|lmp", "Pregnancy status where relevant"), (r"urine (?:test|routine|culture)", "Urine test")], 0),
    ([r"headache|migraine"], "Migraine", "Recurrent headache with nausea or sensitivity to light is typical.",
     [r"nausea|vomit\w*", r"light|noise", r"one[- ]sided|throbbing|unilateral"], [(r"recurr\w*|previous", "Previous similar episodes"), ("systolic", "Blood pressure")], 0),
    ([r"headache"], "Tension-type headache", "A common cause of mild, band-like headache without other features.",
     [r"stress|band[- ]like|tight\w*"], [(r"sudden|gradual", "How it started"), (r"vision|weakness", "Any neurological symptoms")], 0),
    ([r"epigastric|(?:upper )?abdom\w* pain|stomach pain|acidity|heartburn"], "Acid-related dyspepsia or gastritis", "Upper abdominal discomfort related to food is often acid-related.",
     [r"acidity|heartburn|burning", r"meal|food|eating", r"nsaid|ibuprofen|diclofenac"], [(r"weight loss|vomit\w*|black stool", "Alarm features"), (r"right (?:lower|upper)", "Exact site of pain")], 0),
]

TESTS = [
    (FEVER, "Complete blood count", "Can help separate patterns of infection and shows the platelet count."),
    (rf"(?:{COUGH}).*(?:{BREATH}|crackles?|crepitations?)|crackles?|crepitations?", "Chest X-ray", "Looks for pneumonia or other lung changes when chest signs or breathlessness are recorded."),
    (r"tubercul\w*|\btb\b|night sweats|weight loss|ha?emoptysis", "Sputum testing for tuberculosis", "TB risk features are recorded."),
    (r"chills|rigors?|travel\w*", "Malaria test", "Chills or travel are recorded with fever."),
    (r"chest (?:pain|tightness|pressure|heaviness|discomfort)", "12-lead ECG", "Needed early when chest pain is recorded."),
    (r"dysuria|burning (?:urination|micturition)|urinary", "Urine routine and culture", "Confirms infection and guides treatment."),
]
SYMPTOMS = (r"pain\w*|ache\w*|vomit\w*|nausea|rash|dizz\w*|weak\w*|tired\w*|fatigue|swelling|bleed\w*|blood|chills|sweat\w*|"
            r"weight loss|breathless\w*|short(?:ness)? of breath|sore throat|cold|numb\w*|itch\w*|palpitation\w*|sleep\w*|stiff\w*|appetite")
BACKGROUND = (r"diabet\w*|sugar|hypertens\w*|blood pressure|asthma|thyroid|\btb\b|tubercul\w*|allerg\w*|tablet\w*|medicine\w*|smok\w*|"
              r"tobacco|alcohol|surgery|operation|mother|father|family")
DAYS = {"hours": 1 / 24, "days": 1, "weeks": 7, "months": 30, "years": 365}


def prepared_questions(case: str) -> tuple[str, ...]:
    """Questions from the pack that fit the complaint and are not answered in it."""
    return tuple(q for trigger, group in QUESTIONS if affirmed(case, trigger) for covered, q, _ in group if not mentioned(case, covered))


def statements(transcript: str) -> str:
    """Leaves out questions: "Any chest pain?" is not a symptom."""
    return " ".join(s for s in re.split(r"(?<=[.?!])\s+|\n", transcript) if s.strip() and not s.strip().endswith("?"))


def _case_text(ctx: dict) -> str:
    parts = [ctx["chief_complaint"], ctx["history"], ctx["examination"]]
    for a in ctx["answers_to_history_questions"]:
        if a["answer_status"] == "answered":
            parts.append(f"{a['question']}\n{a['answer']}" if a["answer"].lower().startswith("yes") else a["answer"])
    return "\n".join(p for p in parts if p != "not recorded")


class BuiltinProvider:
    name = "builtin"
    model = "demonstration-pack-1"

    def run(self, task, context, passages, schema, request_id, images=()):
        return {"history": lambda: self._history(context), "reasoning": lambda: self._reasoning(context, passages),
                "listen": lambda: self._listen(context), "conversation": lambda: self._conversation(context),
                "patient": lambda: self._patient(context), "report": lambda: self._report(context, images),
                "medicines": lambda: MedicinesOutput(medicines=without_ai(context.get("transcript", ""))),
                "check": lambda: CheckOutput(mismatches=[])}[task]()  # the fixed checks already cover what this pack knows

    def _report(self, ctx, images) -> ReportOutput:
        """Lists the results outside their printed range. It cannot see pictures and says so."""
        found = [] if images else parse(ctx.get("report_text", ""))
        off = [f"{r['analyte']} {r['value_text']} {r['unit']} is {'above' if r['flag'] == 'high' else 'below'} the printed range" for r in found if r["flag"] in ("high", "low")]
        return ReportOutput(
            kind="lab_report" if found else "other", readable=bool(found), name_printed="", report_date="",
            summary=(f"Demonstration reading, not an AI model. {len(found)} results were found and {len(off)} are outside the printed range." if found else
                     "The built-in demonstration cannot read this file. Photos, scans and written reports need a real AI service."),
            values=[], findings=[ReportFinding(text=t, importance="important") for t in off[:10]], fits_case=[], to_check=[])

    def _listen(self, ctx) -> ListenOutput:
        heard = ctx.get("transcript", "")
        said = statements(heard)
        case = _case_text(ctx) + "\n" + said
        everything = case + "\n" + heard + "\n" + "\n".join(ctx["long_term_conditions"])
        asked = {q.lower() for q in ctx.get("already_proposed_questions", [])}
        pool = [q for trigger, group in QUESTIONS if affirmed(case, trigger) for q in group] + GENERAL
        questions = [ProposedQuestion(text=q, reason=why) for covered, q, why in pool if q.lower() not in asked and not mentioned(everything, covered)]
        thoughts = [Point(text=f"Consider {name[0].lower() + name[1:] if name[1:2].islower() else name}", reason=why)
                    for needs, name, why, *_ in CONDITIONS if all(affirmed(case, n) for n in needs)]
        return ListenOutput(questions=questions[:5], warning_signs=[], considerations=thoughts[:4], measurements=[])

    def _conversation(self, ctx) -> ConversationOutput:
        heard = ctx.get("transcript", "")
        parts = clauses(statements(heard))
        terms = "|".join(f"(?:{p})" for p in (SYMPTOMS, *(trigger for trigger, _ in QUESTIONS)))
        pick = lambda test: list(dict.fromkeys(c[0].upper() + c[1:] for c in parts if mentioned(c, terms) and test(affirmed(c, terms))))[:12]  # noqa: E731
        symptoms, denied = pick(bool), pick(lambda hit: not hit)
        return ConversationOutput(
            summary=f"Demonstration summary, picked out by keywords from {len([x for x in heard.splitlines() if x.strip()])} transcript lines. "
                    + ("Mentioned: " + "; ".join(s.lower() for s in symptoms[:5]) + "." if symptoms else "No known symptom words were found."),
            symptoms=symptoms, denied=denied,
            background=list(dict.fromkeys(c for c in parts if mentioned(c, BACKGROUND)))[:8], advice=[],
            unclear=["This is not an AI summary. Read the transcript and correct this text yourself."])

    def _patient(self, ctx) -> PatientHistoryOutput:
        visits = ctx["visits_oldest_first"][::-1]
        done = [v for v in visits if v["status"] == "finalized"]
        who = f"{ctx['age_years']}-year-old" if isinstance(ctx["age_years"], int) else "Patient of unrecorded age"
        sex = f" {ctx['sex']}" if ctx["sex"] in ("male", "female") else ""
        allergies = ctx["allergies"] if isinstance(ctx["allergies"], list) else []
        check = [f"{v['date']}: consultation is unfinished" for v in visits if v["status"] != "finalized"]
        if not allergies and ctx["allergies"] != "status: none_known":
            check.append("Allergies have not been recorded")
        return PatientHistoryOutput(
            overview=f"{who}{sex} with {len(visits)} recorded "
                     f"visit{'s' if len(visits) != 1 else ''}. "
                     + (f"Last diagnosis, on {done[0]['date']}: {done[0]['doctor_diagnosis']}." if done else "No finalized visit yet."),
            problems=ctx["long_term_conditions"], medicines_and_allergies=[*ctx["medicines"], *(f"Allergy: {a}" for a in allergies)],
            visits=[VisitSummary(date=v["date"], text=f"{v['complaint']}. Diagnosis: {v['doctor_diagnosis']}"
                                 + (f". Prescribed: {', '.join(v['medicines_prescribed'])}" if v["medicines_prescribed"] else "")) for v in visits],
            results=ctx["reviewed_lab_results"][-15:], to_check=check)

    def _history(self, ctx) -> HistoryOutput:
        text = _case_text(ctx) + "\n" + "\n".join(ctx["long_term_conditions"])
        asked = {q.lower() for q in ctx.get("already_proposed_questions", [])}
        pool = [q for trigger, group in QUESTIONS if affirmed(ctx["chief_complaint"], trigger) for q in group] + GENERAL
        picked = [ProposedQuestion(text=q, reason=why) for covered, q, why in pool
                  if q.lower() not in asked and not mentioned(text, covered)]
        return HistoryOutput(questions=picked[:7])

    def _reasoning(self, ctx, passages) -> ReasoningOutput:
        text, vitals = _case_text(ctx), ctx["vitals"] if isinstance(ctx["vitals"], dict) else {}
        everything = text + " ".join(ctx["long_term_conditions"]) + str(ctx["confirmed_lab_results"])
        number, _, unit = ctx["duration"].partition(" ")
        days = int(number) * DAYS.get(unit, 1) if number.isdigit() else None

        def refs(words: str) -> list[str]:
            terms = [w for w in words.lower().replace("-", " ").split() if len(w) > 4]
            return [p["ref"] for p in passages if any(t in (p["title"] + p["content"]).lower() for t in terms)][:2]

        def unknown(key: str) -> bool:
            if key == "duration":
                return days is None or days < 14
            if key.isidentifier() and key in ("spo2", "resp_rate", "temperature", "systolic"):
                return key not in vitals
            return not mentioned(everything, key)

        found = []
        for needs, name, why, support, gaps, min_days in CONDITIONS:
            if not all(affirmed(text, n) for n in needs) or (min_days and (days or 0) < min_days):
                continue
            hits = [m for m in dict.fromkeys(affirmed(everything, p) for p in [*needs, *support]) if m]
            if name == "Pulmonary tuberculosis" and days is not None and days >= 14:
                hits.append(f"symptoms for {ctx['duration']}")
            extra = len(hits) - len(needs)
            against = []
            if name.startswith("Viral") and days and days > 14:
                against.append(f"Symptoms for {ctx['duration']}")
            found.append((extra, Differential(
                condition=name, rationale=why, supporting=[h.capitalize() for h in hits], against=against,
                missing=[label for key, label in gaps if unknown(key)],
                evidence_strength="stronger" if extra >= 3 else "partial" if extra else "limited", evidence_refs=refs(name))))
        found.sort(key=lambda x: -x[0])
        differentials = [d for _, d in found[:5]]

        missing = [label for key, label in [("spo2", "Oxygen saturation"), ("resp_rate", "Respiratory rate"),
                                            ("temperature", "Temperature"), ("systolic", "Blood pressure")] if key not in vitals]
        if ctx["examination"] == "not recorded":
            missing.append("Examination findings")
        if days is None:
            missing.append("Duration")
        flat = text.replace("\n", " ")
        tests = [Consideration(text=t, reason=why, evidence_refs=refs(t)) for p, t, why in TESTS
                 if (affirmed(text, p) or (".*" in p and mentioned(flat, p)))]
        return ReasoningOutput(
            problem_representation=self._problem(ctx), sufficient_information=bool(differentials),
            differentials=differentials, red_flags=[], investigations=tests[:5],
            management=[Consideration(text="Agree clear safety-net advice and a review date", reason="Early illness can change, and the differential is still open.", evidence_refs=[])] if differentials else [],
            missing_information=missing,
            uncertainty="These are possibilities to consider, not confirmed diagnoses. Missing details could change the order."
            if differentials else "The demonstration pack has no entry for this presentation, or too little is recorded.",
            limitations="Demonstration content matched by keywords, not an AI model and not clinically validated. It covers only a few common presentations.")

    @staticmethod
    def _problem(ctx) -> str:
        who = f"{ctx['age_years']}-year-old" if isinstance(ctx["age_years"], int) else "Patient of unrecorded age"
        sex = f" {ctx['sex']}" if ctx["sex"] in ("male", "female") else ""
        lasting = f" for {ctx['duration']}" if ctx["duration"] != "not recorded" else ""
        return f"{who}{sex} with {ctx['chief_complaint'].rstrip('.').lower()}{lasting}."
