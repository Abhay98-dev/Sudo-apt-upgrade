import json
import re
from uuid import uuid4

from fastapi import HTTPException

# Any use of "minor" protects the case, unless it is followed by a canal, road or bridge and
# then by known defect wording: "minor canal near Loha needs inspection", "minor road damage".
# Everything else stays protected, so unfamiliar wording about a young person is never missed.
WORKS = (
    r"(?:(?:irrigation|distribution)\s+)?(?:canals?|distributar(?:y|ies)|roads?|bridge|channel"
    r"|(?:bridges|channels)(?=\s+(?:are|were|have|need)\b))"
)
PLACE = r"(?:\s+(?:near|at|in|on|along|behind|beside|outside)(?:\s+[^\s.,;:!?]+){1,4}?)?"
DEFECT = (
    r"(?:block(?:ed|age)|leak(?:s|ing|age)?|damaged?|crack(?:s|ed)?|dry|broken|chok(?:ed|ing)"
    r"|clogged|silted|overflow(?:s|ing)?|collapsed?|eroded|erosion|breach(?:ed)?|flooded"
    r"|waterlogged|potholes?)"
)
STATE = (
    r"(?:is|are|was|were|has|have|needs?)\s+"
    r"(?:(?:been|being|a|an|many|not|badly|completely|partly|fully|urgent)\s+){0,2}"
    rf"(?:{DEFECT}|inspection|repairs?|cleaning|desilting|maintenance)\b"
)
# Without a verb, the defect must end the phrase: "minor road damage inspector" is a person.
NOTED = rf"{DEFECT}(?=\s*(?:[.,;:!?।]|$)|\s+(?:near|at|in|on|along|behind|beside|outside|since)\b)"
PAIR = rf"{WORKS}(?:\s+and\s+(?:minor\s+)?{WORKS})?"
MINOR = rf"minor\b(?!\s+{PAIR}{PLACE}\s+(?:{STATE}|{NOTED}))"


# Reported danger to a person. Kept narrow, so "work was followed up" stays an ordinary complaint.
DANGER = (
    r"|\b(?:being|been|was|were|is|are|keeps?|he|she|they|men|man|someone|boys) follow(?:ed|ing|s) (?:me|us|her|him|home)\b"
    r"|\bfollowed (?:me|us|her|him)\b|\b(?:being|getting) followed\b|\b(?:i|she|he) (?:was|is|am) followed\b"
    r"|electric(?:al)? shock|\bgot (?:a )?shock\b|\bsparks?\b|\bsparking\b|\bbeat(?:en|ing)? (?:me|us|him|her|up)\b|\b(?:was|were|been|being|got) beaten\b"
    r"|\bmen with (?:sticks|weapons|knives)\b|\b(?:scaring|frightening|intimidat\w+) (?:me|us|people|women|residents)\b"
    r"|पीछा कर|पाठलाग|करंट लग|शॉक लाग|शॉक बस|चिंगारी|चिंगारियाँ|ठिणग्या|मारपीट|मारहाण"
)


def sensitive(value):
    return bool(
        re.search(
            MINOR
            + DANGER
            + r"|protected review|medical[- ]service access|electrical cable|hanging wire|live wire|loose wire|threat|exposed wire|electrical hazard|confidential|bribery|corruption|domestic violence|medical record|खुली तार|उघडी तार|गोपनीय|भ्रष्टाचार|harass|assault|sexual|rape\b|molest|abuse|suicid|blackmail|stalk|child|छेड़|छेड|शोषण|उत्पीड़|अल्पवय|बलात्कार|लैंगिक|छळ|धमकी",
            value,
            re.IGNORECASE,
        )
    )


# Case numbers and dates are not personal details, and staff need them to follow a case.
CLOCK = r"(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?"
KEEP = re.compile(
    r"\bGRV-(?:\d{4}-[0-9A-F]{12}|\d{5})\b"
    rf"|(?<![\d+./-])(?:\d{{1,2}}([-/.])\d{{1,2}}\1(?:19|20|१९|२०)\d{{2}}"
    rf"|(?:19|20)\d{{2}}-\d{{2}}-\d{{2}}){CLOCK}(?!\d|[-/.+]\d|\s?[-+]?\d{{4}})",
    re.IGNORECASE,
)

# Python's \w leaves out Devanagari vowel signs, so the word characters are spelled out.
LETTER = r"[A-Za-z\u00C0-\u024F\u0900-\u0963\u0971-\u097F]"
OPEN = r"(?<![\w\u0900-\u0963\u0966-\u097F])"
CLOSE = r"(?![\w\u0900-\u0963\u0966-\u097F])"
# A name ends where the sentence goes on: "my name is Ravi and there is no water".
STOP = (
    r"(?:and|but|or|is|am|are|was|has|have|from|of|in|at|on|near|living|staying|residing|i|we|my|our"
    r"|the|a|an|there|this|not|no|water|road|street|speaking|calling|here|please|since|complain\w*"
    r"|hai|hain|hoon|hu|hun|ahe|aahe|aur|ani|aani|mera|mere|meri|maze|majhe|mazhe|maza|majha|mazha|se|ke|ki|ka"
    r"|bol(?:raha|rahi|rahe|toy|tey|at|ta|ti|te)?|बोल(?:त|ता|ती|ते|तोय|तेय)?"
    r"|है|हैं|हूँ|हूं|और|से|मेरा|मेरे|मेरी|यहाँ|यहां|आहे|आहेत|आणि|व|माझे|माझं|माझा|माझी|माझ्या|येथे|इथे|पानी|पाणी"
    # Labels of the next detail. Taking one as a name would leave its value in view.
    r"|address|pata|patta|permanent|residential|postal|home|house|flat|plot|door|room|quarter|ghar|makan"
    r"|h\.?no|phone|mobile|contact|email|e-mail|case|ticket|regards|yours"
    r"|पता|पत्ता|घर|मकान|फ्लॅट|फ्लैट|प्लॉट|खोली|फोन|फ़ोन|मोबाइल|मोबाईल)"
)
INITIAL = rf"(?-i:[A-HJ-Z]|I(?=\.|[ \t]+[A-Z])){CLOSE}\.?"
WHOLE = rf"(?!{STOP}{CLOSE}){LETTER}(?:{LETTER}|['.\u2019-](?={LETTER}))*\.?"
NAME = rf"(?:(?:{INITIAL}[ \t]*){{0,3}}{WHOLE}|{INITIAL})"
NAMES = rf"{NAME}(?:[ \t]+{NAME}){{0,2}}"
# Runs of spaces are taken once and never retried (*+), or a long run takes minutes to check.
SAID = rf"\s*+(?:(?:is|hai|ahe|aahe|है|आहे){CLOSE})?+\s*+[:=-]?+\s*+"

# After "my name is" the next words are a name in any script or letter case, so only a clear
# end stops it: punctuation, a digit, a word from STOP, or five words.
SPACE = r"[^\S\n]"
PLAIN = r"""[^\s.,;:!?\u0964\u0965\u060C\u06D4"\u201C\u201D()\[\]{}<>|/\\&*#@=+_\u2026\u2013\u2014'\u2018\u2019-]"""
WORD = rf"(?!\d){PLAIN}(?:{PLAIN}|['\u2019-](?={PLAIN}))*+(?!@)"
# A full stop ends the name, except after an initial or a short title: "A. R. Khan", "Md. Khan".
SHORT = (
    r"(?:[A-Za-z]|mohd|md|sk|ch|dr|mrs?|ms|smt|shri|sri|sh|kum|adv|prof|er|capt|col|maj|[\u0904-\u0939]"
    r"|ए|बी|सी|डी|ई|एफ|जी|एच|आई|आय|जे|के|एल|एम|एन|ओ|पी|क्यू|आर|एस|टी|यू|वी|व्ही|डब्ल्यू|एक्स|वाय|वाई"
    r"|झेड|जेड|डॉ|श्री|श्रीमती|सौ|कु|मो|मोहम्मद|प्रा|ॲड|अ‍ॅड|एड)"
)
KIN = r"(?:[sdwc]/o|(?:son|daughter|wife|widow|husband) of)"
# "a" can be an initial. "I" is one only before a full stop or another capital.
LATER = rf"(?!(?!a{CLOSE}|(?-i:I)(?:\.|{SPACE}+(?-i:[A-Z]))|व\.|के\.){STOP}{CLOSE}|{KIN}{CLOSE})"
FIRST = rf"(?!(?:not|no|in|on|at|from|the|there|this|and|but|or|has|was|are|nahi|nahin|aur|नहीं|नाही|और|आणि){CLOSE})"
DOTTED = rf"{SHORT}\.{SPACE}*+(?={LATER}{WORD})"
PART = rf"(?:{DOTTED}){{0,4}}+(?:{SHORT}\.|{WORD}|\({WORD}\))"
QUOTE = r"""["'\u2018\u2019\u201C\u201D]"""
FULL = rf"{PART}(?:{QUOTE}{{0,2}}{SPACE}++{QUOTE}{{0,2}}{LATER}{PART}){{0,4}}"
PERSON = (
    rf"{QUOTE}{{0,2}}\(?{FIRST}{FULL}"
    rf"(?:{SPACE}*+,?{SPACE}*+{KIN}{CLOSE}[.:]?{SPACE}*+{FULL}){{0,2}}"
)
# "Shri Hospital" and "Dr. Ambedkar Road" are places, and the case needs them.
SITE = (
    r"(?:chowk|road|marg|nagar|colony|hospital|clinic|statue|putala|school|college|temple|mandir"
    r"|mandal|market|garden|park|bridge|circle|stadium|library|hall|bhavan|lane|society"
    r"|चौक|रोड|मार्ग|नगर|कॉलनी|कॉलोनी|मंदिर|मंडळ|मंडल|रुग्णालय|अस्पताल|हॉस्पिटल|शाळा|स्कूल|विद्यालय"
    r"|महाविद्यालय|पुतळा|पुतळ्या|उद्यान|बाजार|पूल|पुल|गल्ली|गली|भवन)"
)
NUMBER = r"\s*+(?:number|num|nr|no|नंबर|नं|क्रमांक|क्र)?+\s*+[.:#-]*+\s*+"
# "House 3 days without water" counts days; it is not a house number.
COUNTED = (
    r"(?:day|hour|hr|week|month|year|people|person|famil|resident|time|min"
    r"|din|divas|ghant|taas|hafte|mahin|log|lok|baar|दिन|दिव|घंट|घण्ट|तास|हफ्त|आठवड|महीन|महिन|साल|वर्ष|लोग|लोक|बार)"
)
UNIT = rf"(?:[A-Za-z]{{1,2}}[-/ ]?)?\d[\w/-]*+(?!\s*{COUNTED})"
# An address runs to the end of the sentence, or to where the complaint starts again.
REST = (
    r"(?:(?!\s(?:and|but|where|because|since|aur|lekin|ani|aani|pan|और|लेकिन|जहाँ|जहां|आणि|पण|जिथे)\s)"
    r"(?:[^.\n।!?;]|(?<=\bno)\.|(?<=नं)\.|(?<=\d)\.(?=\d)))+"
)

PRIVATE = [
    r"\S+@\S+",
    r"\+?\d(?:[\s-]?\+?\d){7,}",
    r"\b[A-Z]{5}\d{4}[A-Z]\b",
    # Names, in English, Hinglish, romanised Marathi, Hindi and Marathi.
    (
        rf"{OPEN}(?:my (?:full )?name(?: is|['\u2019]s)|mera (?:pura )?naam|(?:maze|majhe|mazhe|maza|majha) (?:naav|nav)"
        rf"|मेरा (?:पूरा )?नाम|(?:माझे|माझं) (?:पूर्ण )?(?:नाव|नांव)){CLOSE}{SAID}{PERSON}"
    ),
    rf"{OPEN}this is {NAMES}\s+(?:speaking|calling|this side){CLOSE}",
    (
        # "main sach bol raha hoon" is "I am telling the truth", but Khare is also a surname.
        rf"{OPEN}(?:main|mai|mi|मैं|मी)\s+(?!(?:sach|jhooth|jhuth|khara|khare|सच|झूठ|खरं|खरे|खोटं){CLOSE}){NAMES}\s+"
        rf"(?:bol (?:raha|rahi)|boltoy|boltey|bolat ahe|बोल रहा|बोल रही|बोलतोय|बोलतेय|बोलत आहे){CLOSE}"
    ),
    (
        rf"{OPEN}(?:yours (?:faithfully|sincerely|truly)|regards|आपला नम्र|आपली नम्र|भवदीय|प्रार्थी|अर्जदार)"
        rf"\s*+[,:-]?+\s*+{NAMES}"
    ),
    rf"(?:^|(?<=[.,;\n।])){SPACE}*+(?:full )?(?:name|naam|naav|नाव|नाम)\s*+[:=-]\s*+{PERSON}",
    (
        rf"{OPEN}(?:mrs?|ms|smt|shri|shrimati|dr|adv|श्री|श्रीमती|श्रीमान|सौ|डॉ)\.?\s++"
        rf"(?!(?:{NAME}\s+){{0,3}}{SITE}{CLOSE}){NAME}(?:[ \t]+{NAME})?(?:[ \t]+(?=(?-i:[A-Z])){NAME})?"
    ),
    # Home addresses. A street or ward on its own is where the problem is, so it stays.
    (
        rf"{OPEN}(?:h\.?\s?no|(?:house|flat|plot|door|room|quarter)(?=\s*(?:no|number|#|:))|(?:house|flat|door)(?=\s+\d)"
        rf"|ghar|makan|घर|मकान|फ्लॅट|फ्लैट|प्लॉट|खोली){NUMBER}{UNIT}"
    ),
    rf"{OPEN}(?:my|home|permanent|residential|present|current|postal) address{SAID}{REST}",
    rf"{OPEN}(?:address|pata|patta|पता|पत्ता)\s*+:\s*+{REST}",
    rf"{OPEN}(?:mera pata|(?:maza|majha|mazha) patta|मेरा पता|माझा पत्ता){SAID}{REST}",
    rf"{OPEN}i (?:live|stay|reside) at\s++{REST}",
    rf"{OPEN}(?:residing|staying|living) at\s++{REST}",
]
HIDE = re.compile("|".join(PRIVATE), re.IGNORECASE)
# Only capital letters tell "I am Ravi Patil" from "I am very worried", so case matters here.
SELF = re.compile(
    r"\b(?:I am|I'm|I’m)\s+[A-Z][a-z]+\s+(?:[A-Z]\.?\s+)?[A-Z][a-z]+\b(?=\s*(?:[.,;\n]|$|from\b|and\b|living\b|residing\b|resident\b))"
)


def dated(text):
    """A number shaped like a date is kept only if it is a possible date."""
    if text[:4].upper() == "GRV-":
        return True
    parts = [int(p) for p in re.split(r"[-/.]", text[:10].split("T")[0].split(" ")[0])]
    day, month = (parts[2], parts[1]) if len(parts) > 2 and parts[0] > 31 else parts[:2]
    return 1 <= day <= 31 and 1 <= month <= 12 or 1 <= month <= 31 and 1 <= day <= 12


def mask(value):
    """Hides personal details in text that leaves the system. The stored report is unchanged.

    Pattern based: a name given with no introduction or title is not recognised.
    """
    out, start = [], 0
    for m in [*(m for m in KEEP.finditer(value) if dated(m.group())), None]:
        part = value[start : m.start() if m else len(value)]
        out.append(HIDE.sub("[private]", SELF.sub("[private]", part)))
        if m:
            out.append(m.group())
            start = m.end()
    return "".join(out)


def check(ok, message="Action conflicts with current state", status=409):
    if not ok:
        raise HTTPException(status, message)


def audit(s, org, gid, event, actor=None, **details):
    decision_actor = details.pop("decision_actor", None)
    if actor is None:
        if event.startswith("operator.") or event in {"operator_role_change", "policy.updated"}:
            details["actor"] = "ADMIN"
        elif decision_actor == "AI_SYSTEM":
            details["actor"] = "AI_SYSTEM"
        else:
            details["actor"] = "SYSTEM"
    else:
        details["actor"] = "HUMAN"
    if "reason" in details:
        details["reasoning"] = details["reason"]
    if details["actor"] == "AI_SYSTEM":
        score = details.get("confidence")
        if not (
            details.get("model")
            and details.get("reasoning")
            and type(score) in (int, float)
            and 0 <= score <= 1
        ):
            raise ValueError("Incomplete AI decision")
    s.run(
        "insert into audit_logs(org,target,event,actor,details) values(:o,:g,:e,:a,cast(:d as jsonb))",
        o=org,
        g=gid,
        e=event,
        a=actor,
        d=json.dumps(details, default=str),
    )


def emit(s, org, gid, kind, **payload):
    event = uuid4()
    s.run(
        "insert into outbox_events(id,org,gid,kind,payload) values(:id,:o,:g,:k,cast(:p as jsonb))",
        id=event,
        o=org,
        g=gid,
        k=kind,
        p=json.dumps(payload, default=str),
    )
    return event


def history(s, g, actor, note="", event=None):
    o, i = g["org"], g["id"]
    s.run(
        "insert into status_history(org,gid,status,actor,note) values(:o,:i,:st,:a,:n)",
        o=o,
        i=i,
        st=g["status"],
        a=actor,
        n=note,
    )
    audit(s, o, i, event or g["status"], actor, version=g["version"])
    emit(s, o, i, "notify", message=event or g["status"], recipient=g["citizen"])
    from app.modules.dispatch import schedule

    if g["status"] == "REOPENED":
        schedule(s, g, "GRIEVANCE_REOPENED")
    if g["status"] == "RESOLVED":
        schedule(s, g, "GRIEVANCE_RESOLVED")
    if g["officer"] and g["status"] == "ASSIGNED":
        emit(s, o, i, "notify", message="ASSIGNED", recipient=g["officer"])


def read_master(s, org):
    s.run("select pg_advisory_xact_lock_shared(hashtextextended(:scope,0))", scope=f"master:{org}")


def lock(s, scope):
    s.run("select pg_advisory_xact_lock(hashtextextended(:scope,0))", scope=scope)


def check_member(s, actor):
    """Serialize mutations with role changes by the operator CLI."""
    s.run("select pg_advisory_xact_lock_shared(hashtextextended(:key,0))", key=f"roles:{actor.org}")
    check(
        s.one(
            """select 1 from organization_memberships where org=:o and uid=:u and active and role=:role and restricted=:r""",
            o=actor.org,
            u=actor.uid,
            role=actor.role,
            r=actor.restricted,
        ),
        "Refresh membership",
        403,
    )
