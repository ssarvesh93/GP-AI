"""The voice that speaks to patients: a calm female voice made for the language, chosen by the app from the patient's language.

Sarvam's newer model, bulbul:v4-flash, has separate voices for each language, with the language in the name. For Malayalam, Punjabi and
Tamil it has no calm female voice yet, so these use the female voice that Sarvam recommends for the language from bulbul:v3. Names are
from Sarvam's voices guide and its Python package (sarvamai 0.1.52).
"""
VOICES = {
    "en-IN": "roopa_en_conversational", "hi-IN": "roopa_hi_companion", "bn-IN": "roopa_bn_conversational", "gu-IN": "pooja_gu_conversational",
    "kn-IN": "chaitra_kn_conversation", "ml-IN": "pooja", "mr-IN": "ishita_mr_conversational", "od-IN": "ipsita_or_customer", "pa-IN": "roopa",
    "ta-IN": "ishita", "te-IN": "kavitha_te_conversation",
}
ANY_LANGUAGE = "roopa"  # speaks every language. Used when Sarvam no longer accepts one of the others.
PACE = 0.9

# Languages that are understood but cannot be spoken yet, and the nearest one that can.
NEAREST = {"ur-IN": "hi-IN", "mai-IN": "hi-IN", "doi-IN": "hi-IN", "kok-IN": "mr-IN"}
RECENT = 12  # pieces of speech


def model(voice: str) -> str:
    return "bulbul:v4-flash" if "_" in voice else "bulbul:v3"


def patient_language(pieces: list[tuple[str, str]], speakable) -> str:
    """The language to speak to the patient, from the latest pieces of speech as (language, English text). Empty when nothing tells.

    A doctor may mix English with the patient's language, so another language counts as soon as it is more than a stray word."""
    amount: dict[str, int] = {}
    for language, text in [p for p in pieces if p[1].strip()][-RECENT:]:
        language = NEAREST.get(language, language)
        if language in speakable:
            amount[language] = amount.get(language, 0) + len(text)
    other = max((k for k in amount if k != "en-IN"), key=lambda k: amount[k], default="")
    if other and amount[other] * 5 >= sum(amount.values()):
        return other
    return "en-IN" if amount else ""
