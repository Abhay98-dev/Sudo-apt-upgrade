import pytest

from app.ai.intake import language, named, typed
from app.ai.roman import BOTH, EN, HI, MR, WEAK, romanized

POTHOLE = "potholes damaged roads"
SUPPLY = "irregular water supply"
MISSED = "missed waste collection"
DUMPED = "open dumping / litter"
LIGHT = "streetlight not working"
LEAK = "pipeline leakage"
DRAIN = "blocked drainage"


def test_word_lists_do_not_overlap():
    assert not MR & HI
    assert not (MR | HI) & BOTH
    assert not (MR | HI | BOTH) & EN
    assert WEAK <= MR | HI | BOTH


@pytest.mark.parametrize(
    "text",
    [
        "Aamchya ithe panyachi pipe futliye",
        "amchya galli madhe kachra uchalla nahi",
        "don divsapasun pani yet nahi",
        "rastyavar motha khadda ahe",
        "gharasamor gatar tumbli ahe",
        "street light band ahe",
        "majhi takrar kuthe ahe",
    ],
)
def test_marathi(text):
    assert romanized(text) == language(text) == "mr"


@pytest.mark.parametrize(
    "text",
    [
        "sadak par bahut gadde hain",
        "hamare yahan pani nahi aa raha hai",
        "kooda nahi uthaya gaya hai ek hafte se",
        "mere ghar ke paas naali band hai",
        "meri shikayat ka kya hua",
        "pani ki pipe toot gayi hai",
    ],
)
def test_hindi(text):
    assert romanized(text) == language(text) == "hi"


@pytest.mark.parametrize("text", ["pani nahi", "rasta kharab", "light band"])
def test_shared_words_decide_nothing(text):
    assert romanized(text) == language(text) == "mixed"


@pytest.mark.parametrize(
    "text",
    [
        "The streetlight near my house is not working",
        "There is a pothole on the main road",
        "Garbage has not been collected for a week",
        "There is no pani in our ghar",
        "Street light not working yet",
        "Loud hum from street light",
        "Mere light rain floods main road",
        "Garbage pick up not up to par, light pole broken",
        "pothole",
        "hello",
        "GRV-2026-0001",
        "Ardhapur",
        "Confirm & Submit",
        "status",
        "C004",
        "",
    ],
)
def test_english_and_commands_are_left_to_the_detector(text):
    assert romanized(text) is None


def test_other_scripts_are_untouched():
    assert language("पाणी supply") == "mixed"
    assert language("रस्त्यावर खड्डा आहे") == "mr"
    assert language("The streetlight is not working") == "en"


@pytest.mark.parametrize(
    ("text", "phrases"),
    [
        ("Aamchya ithe panyachi pipe futliye", [LEAK]),
        ("water pipeline is leaking near the temple", [LEAK]),
        ("pipe line leak ho rahi hai pani beh raha hai", [LEAK]),
        ("water pipe burst", [LEAK]),
        ("panyachi pipeline futli ahe", [LEAK]),
        ("pani ki pipe toot gayi hai", [LEAK]),
        ("sadak par bahut gadde hain", [POTHOLE]),
        ("road pe gaddhe hai", [POTHOLE]),
        ("rasta kharab aahe khup khadde aahet", [POTHOLE]),
        ("rastyavar motha khadda ahe", [POTHOLE]),
        ("don divsapasun pani yet nahi", [SUPPLY]),
        ("hamare yahan pani nahi aa raha hai", [SUPPLY]),
        ("pani nhi aa rha", [SUPPLY]),
        ("pani nahi aaya", [SUPPLY]),
        ("paani nahi aata", [SUPPLY]),
        ("amchya galli madhe kachra uchalla nahi", [MISSED]),
        ("kooda nahi uthaya gaya hai ek hafte se", [MISSED]),
        ("ghantagadi aali nahi", [MISSED]),
        ("kachra uchalla jaat nahi", [MISSED]),
        ("kachra takla ahe", [DUMPED]),
        ("rastyavar kachra padla ahe", [DUMPED]),
        ("kooda dala gaya hai", [DUMPED]),
        ("kachra pada hua hai", [DUMPED]),
        ("street light band ahe", [LIGHT]),
        ("streetlight band hai", [LIGHT]),
        ("street light nahi jal rahi", [LIGHT]),
        ("pathdive band ahet", [LIGHT]),
        ("gharasamor gatar tumbli ahe", [DRAIN]),
        ("mere ghar ke paas naali band hai", [DRAIN]),
        ("drainage choke zale", [DRAIN]),
        ("nali jam ho gayi", [DRAIN]),
        ("Rastyavar  motha\nKHADDA ahe", [POTHOLE]),
        # Two conditions in one report: both are found, so neither can win.
        ("nali band hai aur kachra pada hai", [DUMPED, DRAIN]),
    ],
)
def test_conditions(text, phrases):
    assert typed(text) == phrases


@pytest.mark.parametrize(
    "text",
    [
        "hospital mein gadde nahi hain",
        "gadhe ghum rahe hain sadak par",
        "drainage pipe futla pani rastyavar",
        "gas pipe leak",
        "nali ka pani nahi ja raha",
        "ganda pani aa raha hai",
        "kachra takla nahi",
        "kachra dalne ke liye dustbin nahi hai",
        "nal band hai",
        "pani nahi peena chahiye",
        "the streetlight near my house is not working",
        "there is a pothole on the main road",
        "garbage not collected for a week",
        "my pension has not come",
        "pipe band",
        "",
    ],
)
def test_other_reports_are_not_claimed(text):
    assert typed(text) == []


def test_named():
    assert named("Aamchya ithe panyachi pipe futliye", "Pipeline leakage")
    assert named("kachra takla ahe", "Open dumping / litter")
    # Another service, a report that already carries the label, and two conditions.
    assert not named("Aamchya ithe panyachi pipe futliye", "Irregular water supply")
    assert not named("water pipeline leakage, pipe futli", "Pipeline leakage")
    assert not named("nali band hai aur kachra pada hai", "Blocked drainage")
    assert not named("Irregular water supply", "Irregular water supply")
