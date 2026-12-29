# Area data for spotting outbreaks

GP-AI keeps a separate set of cases without identity. The small area monitor on the Today page reads it now. The full dashboard of the final version, by region and disease, is meant to read the same two tables, so patient records need no new structure for it.

## What is stored

One row in `case_records` for each finalized consultation:

| Column | Example | Note |
| --- | --- | --- |
| `week` | 2026-12-28 | The Monday. The exact day and time are left out. |
| `age_band`, `sex` | 25-44, female | Never the age or date of birth |
| `locality`, `city`, `district`, `state`, `country` | Ribandar, Panaji, North Goa, Goa, India | From the patient's record, otherwise the clinic's own place |
| `pin_area` | 403 | The first three digits of the PIN code |
| `place_source` | patient | Says whether the place is the patient's or the clinic's |

Any number of rows in `case_codes` for each case:

| Column | Example |
| --- | --- |
| `kind` | `symptom`, `diagnosis`, `medicine_taken` (before the visit) or `medicine_given` (at the visit) |
| `code` | `fever`, `dengue`, `metformin`, or `not_in_list` |
| `certainty` | `stated` or `suspected` |

Medicines taken before the visit are kept apart from those given at it, because only the first can have caused the illness. That is what a search for harm from a medicine needs.

The codes come from the doctor's own words, matched with `backend/app/data/illness_codes.json`. An illness outside that list is counted as `not_in_list`, never stored as text. Negated findings are not counted. The list is a starting point and needs a doctor's review.

## How privacy is kept

- No name, phone, address, ABHA number, record number, doctor, exact date or free text is stored in these tables.
- A place that reads like an address, or that contains the patient's name, is left out.
- `case_key` lets an amended consultation replace its own row. It is made with the installation's encryption key and cannot be turned back into a consultation without it.
- Clinics cannot see each other's cases.
- `FEATURES_OFF=area_monitor` hides the monitor.

This is data with the identity removed, not fully anonymous data. In a small village, a rare illness with an age group and sex can still point to one person. Whoever holds the encryption key can also link a case back. So treat these tables as health data.

## What the monitor says, and what it does not

"More than usual" means at least three cases in this week and last week together, and at least twice the usual number in the weeks before. This is a simple count from one clinic. It cannot predict an epidemic. It can only show that something is worth a closer look.

## Before the shared dashboard is built

1. Combine clinics only through a separate read-only account that can open these two tables and nothing else.
2. Hide every count below a safe number, such as 5, and drop the locality level in small places.
3. Tell patients in the privacy notice that data without identity is used for public health, and have the DPDP Act position reviewed by a lawyer.
4. Agree with each clinic in writing before its counts are shared.
5. Have an epidemiologist choose the statistical method. It should allow for season, for clinics that join or leave, and for days when a clinic is closed.
6. Map the codes to ICD with a clinical coder. Many already carry an ICD-10 code.
