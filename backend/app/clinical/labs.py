"""Lab report reading. Extracted values are proposals: nothing is saved as confirmed without the doctor's review."""
import io
import re
from datetime import date, datetime

from pypdf import PdfReader

ANALYTES = {
    "haemoglobin": r"ha?emoglobin|hgb|hb", "hba1c": r"hba1c|glycated ha?emoglobin|glycosylated ha?emoglobin",
    "wbc": r"(?:total )?(?:wbc|white blood cell|leu[ck]ocyte)s?(?: count)?|tlc", "platelets": r"platelets?(?: count)?",
    "rbc": r"rbc(?: count)?|red blood cells?(?: count)?", "haematocrit": r"ha?ematocrit|pcv|hct", "mcv": r"mcv",
    "neutrophils": r"neutrophils?", "lymphocytes": r"lymphocytes?", "eosinophils": r"eosinophils?", "esr": r"esr",
    "crp": r"crp|c[- ]reactive protein", "creatinine": r"(?:serum )?creatinine", "urea": r"(?:blood |serum )?urea",
    "sodium": r"(?:serum )?sodium", "potassium": r"(?:serum )?potassium", "chloride": r"(?:serum )?chloride",
    "glucose_fasting": r"(?:fasting (?:blood |plasma )?(?:glucose|sugar)|fbs|(?:glucose|blood sugar),? ?\(?fasting\)?)",
    "glucose_pp": r"(?:post ?prandial (?:blood )?(?:glucose|sugar)|ppbs)", "glucose_random": r"(?:random (?:blood )?(?:glucose|sugar)|rbs)",
    "bilirubin_total": r"(?:total bilirubin|bilirubin,? ?\(?total\)?)", "alt": r"alt|sgpt(?: ?\(alt\))?", "ast": r"ast|sgot(?: ?\(ast\))?",
    "alp": r"alkaline phosphatase|alp", "albumin": r"(?:serum )?albumin", "cholesterol": r"total cholesterol|cholesterol,? ?\(?total\)?",
    "ldl": r"ldl(?:[- ]cholesterol)?", "hdl": r"hdl(?:[- ]cholesterol)?", "triglycerides": r"triglycerides?",
    "tsh": r"tsh|thyroid stimulating hormone", "t3": r"t3|total t3", "t4": r"t4|total t4", "uric_acid": r"(?:serum )?uric acid",
    "calcium": r"(?:serum )?calcium", "vitamin_d": r"vitamin d.*", "vitamin_b12": r"vitamin b-?12",
}
_NUM = r"\d[\d,]*(?:\.\d+)?"
_UNIT = r"%|(?:x\s*)?10\^?\d+\s*/\s*\w+|[a-zµμ]+\s*/\s*[\w.]+|/\s*\w+|fl|pg|lakhs?(?:\s*/\s*\w+)?|ratio"
_LINE = re.compile(
    rf"^(?P<name>[A-Za-z][A-Za-z0-9 ()/.,\-]*?)\s*[:\s]\s*(?P<value>[<>]?\s*{_NUM})\s*(?:(?:H|L|High|Low|\*)\s+)?"
    rf"(?P<unit>{_UNIT})?\s*(?:(?:H|L|High|Low|\*)\s+)?[\(\[]?\s*"
    rf"(?:(?P<low>{_NUM})\s*(?:-|–|to)\s*(?P<high>{_NUM})|(?P<op><=?|>=?|up ?to|below|above)\s*(?P<limit>{_NUM}))?", re.I)
_SKIP = re.compile(r"^(?:age|date|page|phone|mobile|tel|ref|reg|sample|lab|patient|uhid|bill|dob|time|address|pin)\b", re.I)
_DATE = re.compile(r"\b(\d{1,2})[/\-. ](\d{1,2}|[A-Za-z]{3,9})[/\-. ,]+(\d{4})\b|\b(\d{4})-(\d{2})-(\d{2})\b")


def number(text: str) -> float | None:
    try:
        return float(text.replace(",", "").strip())
    except ValueError:
        return None


def analyte_key(name: str) -> str | None:
    clean = re.sub(r"\s+", " ", name.strip(" :.-")).lower()
    return next((k for k, p in ANALYTES.items() if re.fullmatch(p, clean)), None)


def flag(value: float | None, low: float | None, high: float | None) -> str:
    """Compare only with the range printed on this report. This is not an interpretation."""
    if value is None or (low is None and high is None):
        return "no_range"
    if low is not None and value < low:
        return "low"
    return "high" if high is not None and value > high else "within"


def sniff(data: bytes) -> str | None:
    """Identify the file from its content, not its name."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return "image/jpeg" if data.startswith(b"\xff\xd8\xff") else None


def pdf_text(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            return ""
        return "\n".join(page.extract_text() or "" for page in reader.pages[:20])[:200_000]
    except Exception:  # damaged file: the original is kept and the doctor reviews it by eye
        return ""


def _parse_date(line: str) -> date | None:
    for m in _DATE.finditer(line):
        try:
            if m[4]:
                d = date(int(m[4]), int(m[5]), int(m[6]))
            elif m[2].isdigit():
                d = date(int(m[3]), int(m[2]), int(m[1]))  # day first, as written in India
            else:
                d = datetime.strptime(f"{m[1]} {m[2][:3].title()} {m[3]}", "%d %b %Y").date()
        except ValueError:
            continue
        if date(1990, 1, 1) <= d <= date.today():
            return d
    return None


def report_date(text: str) -> date | None:
    lines = [ln for ln in text.splitlines() if not re.search(r"birth|dob", ln, re.I)]
    for wanted in (r"collect|sample", r"report", r"date"):
        for ln in lines:
            if re.search(wanted, ln, re.I) and (d := _parse_date(ln)):
                return d
    return None


def parse(text: str) -> list[dict]:
    out, seen = [], set()
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if not line or _SKIP.match(line) or not (m := _LINE.match(line)):
            continue
        name, unit = m["name"].strip(" :-"), re.sub(r"\s", "", m["unit"] or "")
        key = analyte_key(name)
        low, high = (number(m["low"]), number(m["high"])) if m["low"] else (None, None)
        if m["limit"]:
            if m["op"].lower().startswith((">", "above")):
                low = number(m["limit"])
            else:
                high = number(m["limit"])
        has_range = low is not None or high is not None
        if not key and not (unit and has_range):
            continue  # not recognisable as a result
        value_text = m["value"].replace(" ", "")
        exact = value_text[0] not in "<>"
        value = number(value_text) if exact else None
        ident = key or name.lower()
        clear = bool(key and unit and has_range and exact and ident not in seen)
        seen.add(ident)
        out.append({"analyte": name[:120], "analyte_key": (key or name.lower())[:60], "value_text": value_text, "value": value,
                    "unit": unit, "ref_low": low, "ref_high": high, "flag": flag(value, low, high),
                    "certainty": "clear" if clear else "uncertain", "source_line": line[:300]})
    return out[:80]
