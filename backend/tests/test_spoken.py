import pytest

from app.clinical.spoken import confirmed_by, digits, find, new_readings


def got(text):
    return {r.vital: r.value for r in find(text)}


@pytest.mark.parametrize("text,expected", [
    ("Oxygen is 94 percent.", {"spo2": 94}),
    ("Your oxygen level is ninety four.", {"spo2": 94}),
    ("SpO2 is showing 88%.", {"spo2": 88}),
    ("Pulse oximeter shows 97.", {"spo2": 97}),
    ("98% oxygen saturation.", {"spo2": 98}),
    ("Temperature is 101.2.", {"temperature": 38.4}),
    ("Temperature is one hundred and one point two Fahrenheit", {"temperature": 38.4}),
    ("Temp 38.5 degrees Celsius", {"temperature": 38.5}),
    ("Your BP is 130 by 80, and pulse is 88.", {"systolic": 130, "diastolic": 80, "pulse": 88}),
    ("Blood pressure is one thirty over eighty.", {"systolic": 130, "diastolic": 80}),
    ("B.P. 150/95", {"systolic": 150, "diastolic": 95}),
    ("Heart rate is 72 beats per minute.", {"pulse": 72}),
    ("Respiratory rate is 22.", {"resp_rate": 22}),
    ("Your weight is 72 kilos.", {"weight": 72}),
    ("Random blood sugar is 210.", {"glucose": 210}),
    ("What is the oxygen? 93.", {"spo2": 93}),
    ("Can you check the blood pressure? It's 140 by 90.", {"systolic": 140, "diastolic": 90}),
])
def test_reads_present_values(text, expected):
    assert got(text) == expected


@pytest.mark.parametrize("text", [
    "Is your oxygen 94?", "What is your temperature?", "The temperature was 102 yesterday.", "I had a temperature of 102 at home.",
    "Oxygen should be above 94.", "If the oxygen goes below 92, call me.", "My mother's sugar is 250.", "Keep BP below 130 by 80.",
    "Give oxygen 2 litres.", "I had fever for 3 days.", "Take the tablet 500 mg twice a day.", "I am 45 years old.", "I lost 5 kg weight.",
    "Oxygen is 940.", "Blood pressure is 80 by 130.", "My weight is 72 pounds.", "Normal is 98.6.", "Sugar tablets 500 mg.",
    "Temperature is 72.", "I have had this for 94 days.", "The pulse is not 88.", "Fever of 102 last night.",
])
def test_leaves_out_what_is_not_a_present_reading(text):
    assert got(text) == {}


def test_spoken_numbers():
    assert digits("ninety eight point six") == "98.6"
    assert digits("one hundred and thirty") == digits("one thirty") == "130"
    assert digits("nine eight") == "98"
    assert digits("one ten by seventy") == "110 by 70"
    assert digits("one hundred two") == "102"


def test_a_reading_can_be_split_between_two_pieces():
    assert new_readings("Let me check. Your oxygen is", "94 percent. Good.")["spo2"].value == 94
    assert new_readings("Oxygen is 94.", "Temperature is 99.") .keys() == {"temperature"}  # the old value is not read again
    assert new_readings("Oxygen is ninety four.", "Cough since when?") == {}
    assert new_readings("Oxygen is 90.", "Again, oxygen is 95. Now oxygen is 96.")["spo2"].value == 96


def test_an_ai_reading_needs_words_that_were_said():
    said = "Okay. The finger thing says ninety one percent. Sit down."
    assert confirmed_by("The finger thing says ninety one percent", 91, said)
    assert not confirmed_by("The oxygen is 91", 91, said)
    assert not confirmed_by("The finger thing says ninety one percent", 98, said)
