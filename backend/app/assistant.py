"""Drishti, the doctor's voice assistant: finds commands in what was said, and keeps them out of the conversation.

Only speech that begins with the name counts. Everything here is plain rules. What the rules do not know may be given to an AI, which can
only choose from the same list. Nothing in this file changes a record: the screen carries out a command, and asks the doctor before it saves.
"""
import re
from datetime import date
from typing import NamedTuple

from .clinical import spoken
from .clinical.drugs import get_source
from .clinical.spoken import digits


class Command(NamedTuple):
    name: str  # one of NAMES, "wake" for the name alone, or "unknown"
    arg: str = ""
    text: str = ""  # what to write, for "write"
    said: str = ""


STEPS = {"history": r"history|complaints?", "exam": r"exam(?:ination)?|vitals?|vital signs", "assessment": r"assessment|diagnosis|reasoning",
         "tests": r"reports?|labs?|lab reports?|scans?|documents?|test results?", "medicines": r"medicines?|medications?|prescriptions?|drugs?|tablets?",
         "plan": r"plan|follow[- ]?up", "signoff": r"sign[- ]?off|final page|last page|final step"}
FIELDS = {"complaint": r"(?:chief |main |presenting )?complaint", "history": r"(?:patient(?:'s)? )?history", "examination": r"exam(?:ination)?(?: findings?)?",
          "assessment": r"(?:working |provisional )?diagnosis|assessment", "plan": r"(?:management |treatment )?plan|advice",
          "investigations_ordered": r"tests?(?: ordered)?|investigations?", "follow_up_note": r"follow[- ]?up note"}
NAMES = ("open", "next", "back", "show_suggestions", "hide_suggestions", "suggest_questions", "ask_patient", "stop_asking", "start_recording", "stop_recording",
         "summarise", "patient_summary", "review_case", "check_medicines", "find_medicines", "write", "follow_up", "save_values", "save_medicines", "prepare_note",
         "finish", "analyse_reports", "reminder", "whats_left", "reopen", "print", "add_report", "photo", "phone_camera", "mute", "unmute", "yes", "no", "help", "off", "prescribe", "values")
# These are things the doctor says for the record, so the words stay in the conversation, without the name.
KEPT = ("prescribe", "values")

_CALL = r"(?:^|(?<=[.?!\n,;]))\s*(?:(?:hey|hi|hello|ok|okay|so|now|and|yes)[\s,]+)?"
_NAME = (r"(?:d[ie]?h?r[iu]e?e?sh?t+h?(?:i|y|ee|e)|t[h]?rish?t+h?[iy]|दृष्टि|द्रिष्टि|दृष्टी|দৃষ্টি|દૃષ્ટિ|દ્રષ્ટિ|ದೃಷ್ಟಿ|ദൃഷ്ടി|ଦୃଷ୍ଟି|ਦ੍ਰਿਸ਼ਟੀ|"
         r"திருஷ்டி|த்ரிஷ்டி|దృష్టి)(?!\w)(?!'s|\s+(?:is|was|has|had|who|and i)\b)")
# "Drishti" means sight, so a translation may say this instead. It counts only in front of a command that the rules know.
_MEANING = r"(?:vision|eye ?sight|sight|view)(?=\s*[,.!:])"
_FIND = re.compile(rf"{_CALL}(?:(?P<sure>{_NAME})|(?P<maybe>{_MEANING}))[\s,.!:;-]*", re.I)

_ANY = lambda d: "|".join(f"(?P<{k}>{v})" for k, v in d.items())  # noqa: E731
_POLITE = r"^(?:please |can you |could you |will you |kindly |just |now |let us |let's |i want (?:you )?to |go ahead and )*"
_END = r"(?: (?:now|please|page|tab|screen|section|step|for me|again|here))*$"
_VERB = r"(?:write|add|note|put|enter|record|type|save|fill)(?: down)?(?: that)?"

_SIMPLE = [
    ("yes", r"(?:yes|yeah|yep|ok|okay|confirm(?:ed)?|save(?: (?:it|this|that))?|do it|go ahead|correct|that is (?:right|correct)|add (?:it|this|them)|proceed)(?: (?:save|confirm|add|do)(?: (?:it|this|them))?)?"),
    ("no", r"(?:no|nope|cancel(?: (?:it|this|that))?|discard(?: (?:it|this|that))?|(?:do not|don't) (?:save|add|do)(?: (?:it|this|that))?|leave it|never ?mind|wrong)"),
    ("help", r"(?:help(?: me)?|what can (?:i say|you do)|(?:show|list|open) (?:me )?(?:the |all )?(?:commands?|help))"),
    ("off", r"(?:(?:turn|switch) (?:yourself )?off|go to sleep|sleep|stop listening to me|(?:turn|switch) off (?:drishti|the assistant|yourself)|good ?bye)"),
    ("stop_asking", r"(?:stop|end|finish|pause) (?:asking|the questions?|questioning|questions|the interview)(?: (?:the )?(?:patient|questions?))?|(?:return|go back|come back) to (?:the )?doctor"),
    ("ask_patient", r"(?:start asking|begin asking|ask|talk to|speak (?:to|with)|question|interview)(?: (?:the )?(?:questions?|patient|him|her|them))+(?: (?:the |some |your )?questions?)?|start (?:the )?(?:questions?|interview)|(?:continue|resume) (?:asking|the questions?)(?: (?:the )?patient)?"),
    ("suggest_questions", r"(?:suggest|find|give|show|what)(?: me)?(?: (?:the|some|more|missing))*(?: questions?)(?: (?:to ask|should i ask|i should ask|are missing))?|what (?:else )?(?:should|can|do) i ask"),
    ("hide_suggestions", r"(?:hide|close|remove) (?:the |your )?suggestions?"),
    ("show_suggestions", r"(?:show|open|display|give|what are)(?: me)?(?: (?:the|your|all))* suggestions?|what do you (?:suggest|think)"),
    ("stop_recording", r"(?:stop|end|pause|finish) (?:the )?(?:recording|listening|microphone|mic|conversation)"),
    ("start_recording", r"(?:start|begin|resume|continue|turn on) (?:the )?(?:recording|listening|microphone|mic)(?: again)?|record (?:again|more|the conversation|this)"),
    ("mute", r"(?:mute(?: yourself)?|be quiet|(?:be |stay |go )?silent|(?:stop|do not|don't) (?:talk|talking|speak|speaking)|(?:turn|switch) off (?:the |your )?(?:voice|sound)|(?:voice|sound) off|text only|(?:disable|stop) (?:the |your )?voice)"),
    ("unmute", r"(?:unmute(?: yourself)?|(?:turn|switch) on (?:the |your )?(?:voice|sound)|(?:voice|sound) on|speak(?: again| to me| up)?|talk(?: again| to me)|(?:enable|start) (?:the |your )?voice|you can (?:speak|talk))"),
    ("analyse_reports", r"(?:analy[sz]e|review|read|check|explain|interpret|summari[sz]e|study|(?:give|show|present|tell)(?: me)?(?: (?:the|your|an?))* (?:analysis|summary) (?:of|on|about))(?: (?:the|these|this|all|uploaded|new|patient's|lab|medical))* (?:reports?|scans?|labs?|test results?|documents?|x[- ]?rays?)(?: (?:which (?:is|are|were) )?(?:uploaded|added|here))?|what do the reports (?:say|show)"),
    ("patient_summary", r"(?:show|open|read|give|tell|display|present)(?: me)?(?: (?:the|this|a|his|her|their))*(?: patient(?:'s)?)? (?:summary|old records?|past records?|(?:whole|full|entire|complete|past|previous|old|medical)(?: medical)? (?:history|records?)|previous visits?)(?: of (?:the |this )?(?:patient|history))?"),
    ("summarise", r"(?:summari[sz]e|write (?:a |the )?summary|make (?:a |the )?summary|prepare (?:a |the )?summary)(?: (?:of )?(?:the |this |our )?(?:conversation|discussion|consultation|talk))?"),
    ("review_case", r"(?:present|give|show|tell|share|what is|start|do)(?: me)?(?: (?:the|your|an?))* (?:analysis|opinion|assessment of|thoughts?)(?: (?:on|of|about|for)?(?: (?:the|this|his|her|patient's|medical|whole))* (?:history|case|patient|findings|symptoms|conversation))?|analy[sz]e(?: (?:the|this|his|her|patient's|medical|whole))* (?:history|symptoms|conversation)|(?:review|analy[sz]e|assess|think about)(?: (?:the|this))? (?:case|patient|findings)|(?:suggest|give|show|what (?:is|are))(?: me)?(?: (?:the|a|possible|some))* (?:diagnos[ie]s|conditions?)(?: (?:be|here))?|what (?:could|can) (?:this|it) be"),
    ("check_medicines", r"(?:check|verify|review)(?: (?:the|these|this|all))* (?:medicines?|medications?|prescriptions?|drugs?|interactions?|allerg(?:y|ies))|(?:run|do)(?: (?:the|a))? (?:medication|medicine|drug) check"),
    ("find_medicines", r"(?:fill|find|get|take|look for)(?: in)?(?: (?:the|all))* (?:medicines?|prescriptions?) (?:from|in) (?:the |our )?(?:conversation|discussion|recording)"),
    ("save_medicines", r"(?:save|add|confirm|accept)(?: (?:the|these|this|all|both|heard))* (?:medicines?|medications?|prescriptions?|drugs?|tablets?)(?: to (?:the )?prescription)?"),
    ("save_values", r"(?:save|add|confirm|accept)(?: (?:the|these|this|all|both|heard))* (?:values?|vitals?|vital signs|readings?|measurements?)"),
    ("prepare_note", r"(?:prepare|make|write|create|draft)(?: (?:the|a|my))* (?:notes?|soap notes?|case sheet|patient instructions|documents?)|send (?:it |this )?(?:for|to) review"),
    ("finish", r"(?:finish|end|close|complete|finali[sz]e|sign[- ]?off)(?: (?:the|this|my))* (?:consultation|visit|case|appointment|session)|(?:the )?consultation is (?:over|finished|complete|done)|finali[sz]e(?: it)?|we are done"),
    ("whats_left", r"(?:what (?:is|else is|have i|did i|do i|should i do|is still|else)(?: (?:left|missing|forget|forgotten|forgot|next|need|to do|pending|remaining|i))*|(?:did|have) i (?:forget|forgotten|miss|missed)(?: (?:anything|something))?|(?:check|show)(?: me)? what is (?:left|missing|pending)|anything (?:left|missing|else))"),
    ("reopen", r"(?:return|go back|change back|reopen|move)(?: (?:it|this|the consultation|the note))? to draft|reopen(?: (?:the|this))? (?:consultation|case|draft)|unlock(?: (?:it|the fields))?"),
    ("print", r"print(?: (?:it|this|out|the|for|patient|patient's|instructions?|prescription|case sheet|copy|a))*"),
    ("phone_camera", r"(?:use|connect|open)(?: (?:my|the|a))* (?:phone|mobile)(?: (?:as (?:the |a )?)?camera)?(?: for (?:the |this )?(?:report|photos?))?"),
    ("photo", r"(?:take|click|capture)(?: (?:a|an|the|another|one|more))* (?:photos?|pictures?|snaps?|images?)(?: of (?:the |this |a |paper )*(?:reports?|scans?|papers?|pages?|documents?))?|photograph(?: (?:the|this|a|paper))* (?:reports?|scans?|papers?|pages?|documents?)|open (?:the )?camera|scan (?:the |this |a )?(?:report|paper|page|document)"),
    ("add_report", r"(?:upload|add|attach)(?: (?:a|an|the|new|another|lab|medical))* (?:reports?|scans?|documents?|files?|x[- ]?rays?)"),
    ("next", r"(?:go to |open |show )?(?:the )?next(?: (?:page|step|tab|screen|section))?|move on|continue"),
    ("back", r"(?:go |move )?back|(?:go to |open )?(?:the )?previous(?: (?:page|step|tab|screen|section))?"),
]
_SIMPLE = [(n, re.compile(rf"{_POLITE}(?:{p}){_END}", re.I)) for n, p in _SIMPLE]
_OPEN = re.compile(rf"{_POLITE}(?:open|go to|show|take me to|move to|switch to|display|come to)(?: me)?(?: (?:the|up|to|patient's))*\s+(?:{_ANY(STEPS)}){_END}", re.I)
_WRITE = re.compile(rf"{_POLITE}{_VERB}\s+(?:in|into|to|under|for|as)?\s*(?:the |my )?(?:{_ANY(FIELDS)})\b\s*(?:notes?\b)?[\s:,.-]*(?:(?:that|as|is)\s+)?(?P<body>.+)$", re.I | re.S)
_WRITE_END = re.compile(rf"{_POLITE}{_VERB}\s+(?P<body>.+?)\s+(?:in|into|to|under|as)\s+(?:the |my )?(?:{_ANY(FIELDS)})\W*$", re.I | re.S)
_IS = re.compile(rf"{_POLITE}(?:the |my )?(?:{_ANY(FIELDS)})\s*(?:is|are|:)\s+(?P<body>.+)$", re.I | re.S)
_NOTE = re.compile(rf"{_POLITE}(?:write|note|type)(?: down)?(?: that)?[\s:,]+(?P<body>.+)$", re.I | re.S)
_WHEN = (r"(?:(?:after|in|for|on|to|by|at)\s+)*(?:(?P<n>\d{1,3}|an?|next|one|two|three|four|six) (?P<unit>day|week|month)s?(?: time)?|(?P<tomorrow>tomorrow)|(?:next |this |coming )*(?P<weekday>monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
         r"|(?:the )?(?P<d1>\d{1,2})(?:st|nd|rd|th)?(?: of)? (?P<m1>[a-z]{3,9})(?: \d{4})?|(?P<m2>[a-z]{3,9}) (?:the )?(?P<d2>\d{1,2})(?:st|nd|rd|th)?(?: \d{4})?)")
_VISIT = r"(?:(?:the |an? |his |her |their )?(?:next |new )?(?:follow[- ]?up|appointment|visit|review|consultation|check[- ]?up)(?: (?:visit|date|appointment))?)"
_FOLLOW = re.compile(rf"{_POLITE}(?:(?:set(?: up)?|setup|add|schedule|fix|make|plan|book|arrange|enable|give)\s+)?(?:{_VISIT}|call (?:the )?(?:patient|him|her|them) back|come back|see (?:the )?(?:patient|him|her|them) again)"
                     rf"(?: (?:is|to|be|again|date))*(?: {_WHEN})?(?: please)?$", re.I)
_WHEN_ALONE = re.compile(rf"{_POLITE}{_WHEN}(?: please)?$", re.I)
_CHANNEL = r"(?P<email>e[- ]?mails?|mail)|(?P<whatsapp>whats ?app)|(?P<sms>sms|text messages?|messages?)"
_REMIND = re.compile(rf"{_POLITE}(?:(?:set(?: up)?|setup|send|add|schedule|enable|turn on|use|make|create|arrange|activate|by|on|through|via|remind)\s+)*(?:(?:an?|the|this|for|to|patient|him|her|them|follow[- ]?up|appointment)\s+)*"
                     rf"(?P<word>reminders?)?(?:\s*(?:an?|the|by|on|through|via|with|using|for|to|patient|him|her|them)\b)*\s*(?:{_CHANNEL})?(?:\s+(?:reminders?|please|to (?:the )?patient|for (?:the )?(?:patient|follow[- ]?up|appointment)))*$", re.I)
_REMIND_VERB = re.compile(rf"{_POLITE}remind (?:the )?(?:patient|him|her|them)\b", re.I)
_NO_REMINDER = re.compile(rf"{_POLITE}(?:cancel|remove|delete|stop|no|do not send|don't send)\s+(?:(?:the|any|a)\s+)?reminders?$", re.I)
_PRESCRIBE = re.compile(rf"{_POLITE}(?:prescribe|start|give|add|write|continue|increase|reduce|change)\b", re.I)


def _which(m: re.Match, names) -> str:
    return next(k for k in names if m.groupdict().get(k))


def _tidy(text: str) -> str:
    text = text.strip(" \n,:;-")
    return text[:1].upper() + text[1:]


_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_FEW = {"a": 1, "an": 1, "next": 1, "one": 1, "two": 2, "three": 3, "four": 4, "six": 6}


def _days(m: re.Match, today: date) -> int | None:
    """How many days from today was said. None when no day was said, or it does not exist."""
    g = {k: (v or "").lower() for k, v in m.groupdict().items()}
    if g["tomorrow"]:
        return 1
    if g["n"]:
        return (_FEW.get(g["n"]) or int(g["n"])) * {"day": 1, "week": 7, "month": 30}[g["unit"]]
    if g["weekday"]:
        return (_DAYS.index(g["weekday"]) - today.weekday() - 1) % 7 + 1
    day, month = g["d1"] or g["d2"], (g["m1"] or g["m2"])[:3]
    if day and month in _MONTHS:
        for year in (today.year, today.year + 1):
            try:
                if (found := (date(year, _MONTHS.index(month) + 1, int(day)) - today).days) > 0:
                    return found
            except ValueError:
                pass
    return None


def understand(words: str, today: date | None = None) -> tuple[Command | None, str]:
    """The command at the start of these words, and what follows it. None when the rules do not know it."""
    words = words.strip()
    first, rest = (re.split(r"(?<=[.?!])\s+|\n", words, maxsplit=1) + [""])[:2]
    plain = re.sub(r"\s+", " ", re.sub(r"[,;:]", " ", first)).strip(" .?!-").lower()
    if not plain:
        return Command("wake"), ""
    for name, pattern in _SIMPLE:
        if pattern.match(plain):
            return Command(name, said=first), rest
    if m := _FOLLOW.match(digits(plain)) or _WHEN_ALONE.match(digits(plain)):
        days = _days(m, today or date.today())
        if days is None and not re.search(r"\d", digits(plain)):
            return Command("follow_up", "", said=first), rest  # the screen asks when
        if days and 1 <= days <= 730:
            return Command("follow_up", str(days), said=first), rest
    if _NO_REMINDER.match(plain):
        return Command("reminder", "none", said=first), rest
    if m := _REMIND.match(plain) or _REMIND_VERB.match(plain):
        g = m.groupdict()
        channel = next((c for c in ("email", "whatsapp", "sms") if g.get(c)), "")
        if channel or g.get("word") or _REMIND_VERB.match(plain):
            return Command("reminder", channel, said=first), rest
    if m := _OPEN.match(plain):
        return Command("open", _which(m, STEPS), said=first), rest
    # A medicine or a reading is for the prescription or the vital signs, not for a text box. A dictated text runs to the end of what was said.
    if m := _WRITE.match(words) or _IS.match(words) or _WRITE_END.match(words):
        field, body = _which(m, FIELDS), _tidy(m["body"])
        return Command("write", field, body.rstrip(" .") if field in ("complaint", "assessment") else body, words), ""  # a phrase, not a sentence
    if _PRESCRIBE.match(plain) and (get_source().find(words) or re.search(r"\b(?:tab(?:let)?|cap(?:sule)?|syrup|injection|inhaler|ointment|drops|\d+\s*m[gl])\b", digits(words), re.I)
                                    or re.match(r"(?:please )?prescribe\b", plain)):
        return Command("prescribe", said=words), ""
    if spoken.find(first):
        return Command("values", said=first), rest
    if m := _NOTE.match(words):
        return Command("write", "", _tidy(m["body"]), words), ""
    return None, ""


def take(text: str, *, awake: bool = False, asking: bool = False, sure: bool = True, today: date | None = None) -> tuple[str, list[Command]]:
    """Splits what was said into the conversation and the commands.

    `awake`: the name alone was said just before, so this may begin with the command. `asking`: GP-AI is asking the patient, so only
    a command to stop counts. `sure`: false when somebody here is called Drishti; then only a known command counts."""
    out, left, at = [], [], 0
    found = list(_FIND.finditer(text))
    if awake and not (found and not text[:found[0].start()].strip()):
        end = found[0].start() if found else len(text)
        command, rest = understand(text[:end], today)
        if command and command.name not in ("wake", *KEPT) and not (asking and command.name != "stop_asking"):
            out.append(command)
            left.append(rest)
            at = end
        elif command and command.name in KEPT and not asking:
            out.append(command)
    for i, m in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(text)
        words = text[m.end():end]
        command, rest = understand(words, today)
        if asking and (not command or command.name not in ("stop_asking", "no")):
            continue
        if asking:
            command = Command("stop_asking", said=command.said)
        if not command or command.name == "wake":
            if m["maybe"] or not sure:
                continue
            command, rest = command or Command("unknown", said=words.strip()), "" if command else text[m.start():end]
        elif command.name in KEPT:
            rest = words
        left += [text[at:m.start()], rest]
        out.append(command)
        at = end
    left.append(text[at:])
    return " ".join(x.strip() for x in left if x.strip()), out


def named(name: str) -> bool:
    """True if a person's name could be taken for the assistant's."""
    return bool(re.search(_NAME, name, re.I))
