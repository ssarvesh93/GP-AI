import io

import pytest
from reportlab.pdfgen import canvas

from app.clinical.labs import parse, report_date

REPORT = ["Sample Diagnostics (fictional)", "Patient: Test Person   Age: 45 Years", "Collected on: 12/11/2026", "Reported: 13-Nov-2026",
          "Haemoglobin 11.2 g/dL 13.0 - 17.0", "Total WBC Count 14,500 /cumm 4000 - 11000", "C-Reactive Protein : 48.5 H mg/L < 5.0",
          "Platelet Count 2.1 lakhs/cumm 1.5-4.5", "Creatinine 0.9 mg/dL 0.7 to 1.3", "TSH <0.01 uIU/mL 0.4-4.0", "Page 1 of 1"]


def pdf(lines):
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for i, ln in enumerate(lines):
        c.drawString(60, 780 - 20 * i, ln)
    c.save()
    return buf.getvalue()


def test_parse_values_units_ranges():
    r = {x["analyte_key"]: x for x in parse("\n".join(REPORT))}
    assert set(r) == {"haemoglobin", "wbc", "crp", "platelets", "creatinine", "tsh"}
    assert (r["haemoglobin"]["value"], r["haemoglobin"]["flag"], r["haemoglobin"]["certainty"]) == (11.2, "low", "clear")
    assert (r["wbc"]["value"], r["wbc"]["flag"]) == (14500, "high")
    assert (r["crp"]["ref_high"], r["crp"]["flag"], r["crp"]["unit"]) == (5.0, "high", "mg/L")
    assert r["platelets"]["flag"] == "within" and r["creatinine"]["flag"] == "within"
    assert (r["tsh"]["value"], r["tsh"]["flag"], r["tsh"]["certainty"]) == (None, "no_range", "uncertain")
    assert str(report_date("\n".join(REPORT))) == "2026-11-12"


def test_missing_unit_or_range_is_uncertain():
    r = parse("Haemoglobin 11.2")[0]
    assert (r["certainty"], r["flag"]) == ("uncertain", "no_range")


def _upload(doc, e, data, name="report.pdf", status=200):
    r = doc.http.post(f"/api/encounters/{e}/documents", files={"file": (name, data)})
    assert r.status_code == status, r.text
    return r.json()


def test_upload_review_and_original(doc, visit, other):
    _, e = visit()
    data = pdf(REPORT)
    w = _upload(doc, e, data)
    d, labs = w["documents"][0], w["labs"]
    assert d["extraction"] == "extracted" and d["extraction_note"] == "" and len(labs) == 6
    assert all(x["status"] == "proposed" for x in labs)
    assert doc("GET", f"/documents/{d['id']}/file").content == data
    other("GET", f"/documents/{d['id']}/file", status=404)
    hb = next(x for x in labs if x["analyte_key"] == "haemoglobin")
    fixed = doc("PUT", f"/lab-results/{hb['id']}", {"status": "confirmed", "analyte": "Haemoglobin", "value_text": "12.1", "unit": "g/dL",
                                                     "ref_low": 13, "ref_high": 17, "report_date": "2026-11-12"})
    x = next(x for x in fixed["labs"] if x["id"] == hb["id"])
    assert x["value"] == 12.1 and x["original"]["value_text"] == "11.2" and x["status"] == "confirmed"
    _upload(doc, e, data, status=409)


def test_wrong_patient_and_unreadable_files(doc, visit):
    _, e = visit(name="Someone Different")
    assert "name was not found" in _upload(doc, e, pdf(REPORT))["documents"][0]["extraction_note"]
    w = _upload(doc, e, b"%PDF-1.4 broken")
    assert w["documents"][1]["extraction"] == "manual_review"
    w = _upload(doc, e, b"\xff\xd8\xff\xe0 photo", "scan.jpg")
    assert "Enter the values yourself" in w["documents"][2]["extraction_note"]
    d = doc("POST", f"/documents/{w['documents'][2]['id']}/results", {"analyte": "Hb", "value_text": "10", "unit": "g/dL", "ref_low": 12})
    assert (d["labs"][0]["analyte_key"], d["labs"][0]["flag"], d["labs"][0]["certainty"]) == ("haemoglobin", "low", "manual")


@pytest.mark.parametrize("data", [b"<html><script>alert(1)</script>", b"MZ\x90", b""])
def test_other_file_types_refused(doc, visit, data):
    _, e = visit()
    _upload(doc, e, data, "report.pdf", status=415)
