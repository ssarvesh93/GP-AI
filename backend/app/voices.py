"""The voices a doctor can choose for the questions spoken to patients.

Names come from Sarvam's voices guide and its Python package (sarvamai 0.1.52). A name with underscores belongs to bulbul:v4-flash and says
its language and style. A plain name belongs to bulbul:v3 and speaks every language. Only calm styles that suit a clinic are listed.
"""
FEMALE = {"priya", "suhani", "ishita", "roopa", "neha", "ritu", "pooja", "simran", "kavitha", "aparna"}
MALE = {"shubh", "ashutosh", "ratan", "rehan", "rohan", "mani", "anand", "amit", "dev", "gokul"}
CHARACTER = {"priya": "cheerful", "suhani": "pleasant and soothing", "ishita": "polished", "roopa": "gentle and soothing", "neha": "warm", "ritu": "lively",
             "pooja": "cheerful", "shubh": "confident", "ashutosh": "traditional", "ratan": "rich and mature", "rehan": "youthful", "rohan": "confident",
             "mani": "calm", "anand": "warm and reassuring"}
STYLES = {"medical": "medical", "therapist": "therapist", "customer": "helpful", "customer_warm": "warm and helpful", "companion": "companion",
          "conversational": "conversation", "conversation": "conversation", "narration": "narration", "narration_gentle": "gentle narration"}

# The first one of each language is used until the doctor chooses.
CATALOG = {
    "en-IN": ["ritu_en_medical", "ishita_en_medical", "simran_en_therapist", "neha_en_customer", "roopa_en_conversational", "dev_en_conversational",
              "shubh_en_narration_gentle", "ishita", "suhani", "roopa", "ratan", "anand"],
    "hi-IN": ["ritu_hi_medical", "ritu_hi_customer_warm", "roopa_hi_companion", "aparna_hi_customer", "roopa_hi_conversational", "shubh_hi_customer",
              "amit_hi_conversational", "mani_hi_conversational", "priya", "suhani", "roopa", "shubh", "ashutosh", "anand"],
    "bn-IN": ["roopa", "suhani", "rehan", "roopa_bn_conversational", "arnab_bn_conversation"],
    "gu-IN": ["priya", "ritu", "ratan", "pooja_gu_conversational", "pooja_gu_customer", "bhavik_gu_conversation"],
    "kn-IN": ["ishita", "neha", "shubh", "ratan", "chaitra_kn_conversation", "chetan_kn_conversation"],
    "ml-IN": ["pooja", "shubh", "sreejith_ml_customer"],
    "mr-IN": ["priya", "ritu", "ratan", "ishita_mr_conversational", "nilesh_mr_conversation"],
    "od-IN": ["pooja", "ritu", "shubh", "ipsita_or_customer"],
    "pa-IN": ["roopa", "suhani", "mani", "anand_pa_customer", "anand_pa_conversation"],
    "ta-IN": ["ishita", "ritu", "ratan", "rohan", "gokul_ta_narration"],
    "te-IN": ["priya", "neha", "shubh", "ratan", "kavitha_te_conversation", "pooja_te_conversation"],
}
SAFE = "priya"  # used when Sarvam no longer accepts the chosen voice
PACE = 0.9


def model(voice: str) -> str:
    return "bulbul:v4-flash" if "_" in voice else "bulbul:v3"


def describe(voice: str) -> dict:
    name, _, rest = voice.partition("_")
    style = STYLES[rest.partition("_")[2]] if rest else CHARACTER[name]
    return {"id": voice, "name": name.capitalize(), "kind": "female" if name in FEMALE else "male" if name in MALE else "", "style": style, "newer": bool(rest)}


def chosen(saved: dict | None, language: str) -> tuple[str, float]:
    """The doctor's voice and speed for a language. A voice that is no longer offered gives way to the first one."""
    voice = (saved or {}).get("voices", {}).get(language)
    return voice if voice in CATALOG[language] else CATALOG[language][0], (saved or {}).get("pace", PACE)
