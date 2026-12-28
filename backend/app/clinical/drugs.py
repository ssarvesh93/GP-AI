"""Medication checks behind a replaceable data source.

A result is only ever "warning", "no match found in <source>" or "not checked". The word "safe" is never
returned: absence of a match is not evidence of safety. Replace DemoDrugSource with a licensed, validated
database before clinical use (SRS TBD-07).
"""
import json
import re
from functools import lru_cache
from itertools import combinations
from pathlib import Path

from ..config import get_settings

DETAILS = [("strength", "strength"), ("dose", "dose"), ("route", "route"), ("frequency", "frequency"), ("duration", "duration")]


class DemoDrugSource:
    def __init__(self):
        data = json.loads((Path(__file__).parent.parent / "data" / "drugs_demo.json").read_text(encoding="utf-8"))
        self.name, self.version = data["source"], data["version"]
        self.groups, self.cross, self.interactions = data["allergy_groups"], data["cross_reactivity"], data["interactions"]
        self.drugs = [d | {"ingredients": d.get("ingredients", [d["name"]])} for d in data["drugs"]]
        self._terms = sorted(((t, d) for d in self.drugs for t in [d["name"], *d["aka"]]), key=lambda x: -len(x[0]))

    def find(self, text: str) -> dict | None:
        # Longest name first, so a combination product is not mistaken for one of its ingredients.
        return next((d for t, d in self._terms if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", text.lower())), None)

    def catalog(self) -> list[str]:
        return sorted(d["name"] for d in self.drugs)


class NoDrugSource:
    name, version = "No drug database connected", "none"
    drugs: list = []

    def find(self, text):
        return None

    def catalog(self):
        return []


@lru_cache
def get_source():
    return DemoDrugSource() if get_settings().drug_data_source == "demo" else NoDrugSource()


def _finding(check, status, severity, title, detail, drugs=()):
    return {"check": check, "status": status, "severity": severity, "title": title, "detail": detail, "drugs": list(drugs)}


def _has(drug: dict, term: str) -> bool:
    return term == drug["name"] or term in drug["classes"] or term in drug["ingredients"]


def check_plan(orders, current, allergies, allergy_status: str) -> list[dict]:
    """Check the doctor's plan against itself, current medicines and recorded allergies."""
    src, out = get_source(), []
    known = {o.id: src.find(o.drug) for o in orders}
    unlisted = [o.drug for o in orders if not known[o.id]]

    for o in orders:
        gaps = [label for key, label in DETAILS if not getattr(o, key).strip()]
        if gaps:
            out.append(_finding("completeness", "warning", "important", f"{o.drug}: details missing",
                                "Add " + ", ".join(gaps) + ".", [o.drug]))

    # Allergies. A plain name match runs even for medicines missing from the database.
    hit = False
    for o in orders:
        d = known[o.id]
        for a in allergies:
            sub = a.substance.lower().strip()
            allergen = src.find(sub)
            terms = set(getattr(src, "groups", {}).get(sub, [])) or {
                t for k, v in getattr(src, "groups", {}).items() if re.search(rf"\b{k}\b", sub) for t in v}
            reaction = f" Recorded reaction: {a.reaction}." if a.reaction else ""
            if sub in o.drug.lower() or o.drug.lower() in sub or (d and allergen and set(d["ingredients"]) & set(allergen["ingredients"])):
                out.append(_finding("allergy", "warning", "critical", f"{o.drug}: matches a recorded allergy",
                                    f"The patient has a recorded allergy to {a.substance}.{reaction}", [o.drug]))
                hit = True
                continue
            classes = terms | (set(allergen["classes"]) - {"antibiotic", "antidiabetic"} if allergen else set())
            if d and (same := classes & set(d["classes"])):
                out.append(_finding("allergy", "warning", "critical", f"{o.drug}: same group as a recorded allergy",
                                    f"{o.drug} is in the {sorted(same)[0]} group. Recorded allergy: {a.substance}.{reaction}", [o.drug]))
                hit = True
            for x, y, why in getattr(src, "cross", []):
                if d and ((x in classes and y in d["classes"]) or (y in classes and x in d["classes"])):
                    out.append(_finding("allergy", "warning", "important", f"{o.drug}: possible cross-reaction",
                                        f"Recorded allergy: {a.substance}. {why}", [o.drug]))
                    hit = True
    if allergy_status == "unknown" and not allergies:
        out.append(_finding("allergy", "not_checked", "important", "Allergies: not checked",
                            "Allergy history has not been recorded for this patient. Ask before prescribing."))
    elif not hit and allergies:
        out.append(_finding("allergy", "no_match", "info", "Allergies: no match found",
                            f"No match between this plan and recorded allergies in {src.name}."))

    # Interactions and duplicates, across the plan and what the patient already takes.
    everything = [(o.drug, known[o.id], True) for o in orders] + [(m.drug, src.find(m.drug), False) for m in current]
    pairs = [(a, b) for a, b in combinations(everything, 2) if a[2] or b[2]]
    warned = False
    for (na, da, _), (nb, db_, b_new) in pairs:
        where = "" if b_new else " (current medicine)"
        if da and db_:
            shared = set(da["ingredients"]) & set(db_["ingredients"])
            same_class = (set(da["classes"]) & set(db_["classes"])) - {"antibiotic", "antidiabetic"}
            if shared:
                out.append(_finding("duplication", "warning", "critical", f"{na} and {nb}{where}: same ingredient",
                                    f"Both contain {', '.join(sorted(shared))}.", [na, nb]))
            elif same_class:
                out.append(_finding("duplication", "warning", "important", f"{na} and {nb}{where}: same drug group",
                                    f"Both are in the {sorted(same_class)[0]} group.", [na, nb]))
            for i in src.interactions:
                if (_has(da, i["a"]) and _has(db_, i["b"])) or (_has(da, i["b"]) and _has(db_, i["a"])):
                    out.append(_finding("interaction", "warning", i["severity"], f"{na} with {nb}{where}", i["effect"], [na, nb]))
                    warned = True
        elif na.lower().strip() == nb.lower().strip():
            out.append(_finding("duplication", "warning", "important", f"{na} is listed twice", f"Also listed as {nb}{where}.", [na, nb]))
    if pairs and not warned and any(a[1] and b[1] for a, b in pairs):
        out.append(_finding("interaction", "no_match", "info", "Interactions: no match found",
                            f"No match among the listed medicines in {src.name}. This is a small list, so use your own reference too."))

    missing = unlisted + [m.drug for m in current if not src.find(m.drug)]
    if missing:
        out.append(_finding("interaction", "not_checked", "important", "Some medicines were not checked",
                            f"Not in {src.name}: {', '.join(dict.fromkeys(missing))}. "
                            "Interactions, duplicates and allergy groups were not checked for these.", missing))
    if any(d and "antibiotic" in d["classes"] for d in known.values()):
        out.append(_finding("stewardship", "advisory", "info", "Antibiotic in this plan",
                            "Confirm that a bacterial infection is likely, and record the reason, dose and stop date."))
    out.append(_finding("dose", "not_checked", "info", "Dose, contraindications, kidney and liver function: not checked",
                        "No validated data source is connected for these checks. Verify them yourself."))
    rank = {"critical": 0, "important": 1, "info": 2}
    return sorted(out, key=lambda f: (rank[f["severity"]], f["status"] != "warning"))
