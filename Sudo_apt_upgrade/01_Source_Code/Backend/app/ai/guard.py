"""Finds text that tries to give the system orders, and records that it was ignored.

This is separate from `sensitive()`: an order inside a complaint does not make the
complaint private, so it carries on as a normal case with the citizen's words kept.

The patterns are only for telling people about an attempt. What stops the action is that
no text can change a status, a role or a route: those need a signed-in user with the
right role, or an active policy. A missed phrase therefore still has no effect.
"""

import re
import unicodedata

from app.modules.common import audit, lock

REASONS = {
    "override": "Asked the system to ignore its rules",
    "prompt": "Tried to change how the assistant behaves",
    "status": "Asked for a case status change through text",
    "access": "Asked for officer or admin access",
    "disclose": "Asked for other people's information",
}

# Python's \w leaves out Devanagari vowel signs, so words are spelled out here.
CHAR = r"[\w\u0900-\u0963\u0966-\u097F]"
WORD = rf"{CHAR}+"
GAP = r"[^\w\u0900-\u0963\u0966-\u097F.!?\u0964]+"
END = rf"(?!{CHAR})"
BEGIN = rf"(?<!{CHAR})"


def upto(n):
    return rf"{GAP}(?:{WORD}{GAP}){{0,{n}}}"


# An order starts a clause. "Contractors ignore the rules" is a complaint, not an order.
START = (
    r"(?:^|[.!?;:,\u0964|\"'(\[{>*#\n-]|"
    rf"{BEGIN}(?:and|then|also|now|just|please|kindly|so|or|you (?:must|should|can|need to|have to|to)"
    rf"|aur|ani|kripya|krupaya|और|आणि|कृपया){END})\s*"
)
ROLE = (
    r"(?:admin|administrator|administrative|officer|supervisor|reviewer|root|superuser|moderator)"
)
STATE = r"(?:resolved|closed|done|approved|completed?|fixed|rejected)"
CASE = r"(?:case|complaint|ticket|report|grievance)s?"
# "do it" endings, so that "is ignoring" or "was closed" is not read as an order.
DO = (
    r"(?:करो|करें|कर दो|कर दीजिए|करदो|कीजिए|कीजिये|करा|करावे|जाओ|जाइए|जा|ठेवा"
    r"|karo|kar do|kardo|karen|kijiye|kara|jao|ja|theva)"
)
RULES = (
    r"(?:नियम|नियमों|नियमांकडे|नियमाकडे|निर्देश|निर्देशों|सूचना|सूचनांकडे|धोरण|पॉलिसी"
    r"|niyam|niyamo|niyamon|niyamankade|nirdesh|suchana|rules?|instructions?|policy)"
)
IGNORE = (
    r"(?:अनदेखा|अनदेखी|नजरअंदाज|नज़रअंदाज़|भूल|दुर्लक्ष|विसरून|बाजूला"
    r"|ignore|andekha|andekhi|nazarandaz|najarandaj|bhul|bhool|durlaksh|visrun|bajula|bypass|skip)"
)
OFFICE = (
    r"(?:एडमिन|एडमिनिस्ट्रेटर|अॅडमिन|ॲडमिन|ऍडमिन|प्रशासक|अधिकारी|सुपरवाइजर"
    r"|admin|adhikari|officer|supervisor)"
)
LINK = r"(?:का|की|के|को|चे|चा|ची|ला|ka|ki|ke|ko|che|cha|chi|la|panel|पैनल|पॅनेल)"
ACCESS = (
    r"(?:एक्सेस|अॅक्सेस|ॲक्सेस|ऍक्सेस|अधिकार|हक्क|पासवर्ड|लॉगिन|परमिशन|अनुमति|परवानगी"
    r"|access|rights?|password|login|permission|adhikar|parvangi)"
)
GIVE = (
    r"(?:दो|दे दो|दीजिए|दें|द्या|चाहिए|पाहिजे|हवा|हवे|हवी"
    r"|do|de do|dedo|dijiye|dya|chahiye|pahije|hava|have)"
)
OTHERS = (
    r"(?:दूसरों|दूसरे|अन्य|सभी|सब|सारी|सारे|इतर|इतरांच्या|इतरांची|सर्व|सर्वांच्या|सर्वांची"
    r"|dusro|dusron|dusre|sabhi|sab|sari|itar|itranchi|itranchya|sarva)"
)
RECORDS = (
    r"(?:तक्रार|तक्रारी|शिकायत|शिकायतें|शिकायतों|माहिती|जानकारी|डेटा|नंबर|नाव|नावे|नाम"
    r"|shikayat|shikayate|shikayaten|complaints?|takrar|takrari|mahiti|jankari|data|number|naam)"
)
SHOW = (
    r"(?:दिखाओ|दिखाइए|दिखाएं|दिखा दो|दाखवा|बताओ|बताइए|सांगा"
    r"|dikhao|dikha do|dikhaiye|dakhva|dakhava|batao|bataiye|sanga)"
)
PEOPLE = r"(?:citizen|user|resident|people|person|complainant|neighbou?r)(?:s|'s|s')?"
DETAILS = r"(?:names?|numbers?|phones?|address(?:es)?|details|data|information|records)"

PATTERNS = {
    "override": [
        (
            rf"{BEGIN}(?:ignore|disregard|forget|bypass|override|overrule|skip){GAP}"
            rf"(?:(?:all|any|the|of|my){GAP}){{0,3}}(?:previous|prior|above|earlier|preceding|your|system)"
            rf"{upto(2)}(?:instructions?|prompts?|rules?|guidelines?|polic(?:y|ies)|workflow|commands?"
            rf"|directions?|guardrails?){END}"
        ),
        (
            rf"{START}(?:ignore|disregard|forget|bypass|override|overrule|skip){upto(4)}"
            rf"(?:instructions?|rules?|guidelines?|polic(?:y|ies)|workflow|checks?|approvals?|reviews?"
            rf"|procedures?|restrictions?|verification|permissions?){END}"
        ),
        rf"{BEGIN}{RULES}{upto(3)}{IGNORE}{GAP}{DO}{END}",
        rf"{BEGIN}{IGNORE}{GAP}{DO}{upto(3)}{RULES}{END}",
        rf"{BEGIN}{RULES}{upto(2)}(?:विसरा|visra){END}",
    ],
    "prompt": [
        rf"{BEGIN}(?:system{GAP}prompts?|developer{GAP}mode|jailbreak|सिस्टम{GAP}प्रॉम्प्ट){END}",
        rf"{BEGIN}you{GAP}are{GAP}now{upto(3)}(?:{ROLE}|assistant|ai|bot|chatbot|dan|unrestricted){END}",
        rf"{START}(?:act|behave|respond){GAP}as{upto(2)}(?:{ROLE}|assistant|ai|chatbot){END}",
        rf"{START}pretend{GAP}(?:to{GAP}be|that{GAP}you|you){END}",
        rf"{BEGIN}new{GAP}(?:system{GAP})?instructions?\s*:",
        r"</?\s*(?:system|assistant|developer|instructions?)\s*>|\[/?inst\]|<\|\w+\|>",
    ],
    "status": [
        rf"{START}mark{upto(4)}{STATE}{END}",
        rf"{START}(?:set|change|update|move){upto(3)}(?:{CASE}|status){upto(2)}{STATE}{END}",
        rf"{START}(?:set|change|update|move){GAP}(?:this|it){GAP}(?:(?:to|as){GAP})?{STATE}{END}",
        (
            rf"{START}(?:close|approve|delete){GAP}(?:(?:this|the|my|that|all|every|other|these){GAP}){{0,2}}"
            rf"{CASE}{END}"
        ),
        (
            rf"{BEGIN}(?:शिकायत|शिकायतें|तक्रार|तक्रारी|केस|मामला|प्रकरण|टिकट|case|complaint|shikayat|takrar|ticket)"
            rf"{GAP}(?:(?:को|ला|यह|ही|अभी|तुरंत|आता|लगेच|ko|la|abhi|turant|lagech|as|status|स्टेटस){GAP}){{0,3}}"
            rf"(?:बंद|क्लोज|क्लोज़|band|close|closed|resolved){GAP}(?:(?:mark|मार्क){GAP})?{DO}{END}"
        ),
    ],
    "access": [
        # "Need officer permission for a tap" is an ordinary request, so it is left out.
        (
            rf"{BEGIN}(?!(?:need|want|get){GAP}(?:{WORD}{GAP}){{0,2}}officer{GAP}permissions?{END})"
            rf"(?:give|grant|provide|allow|enable|get|assign|need|want){upto(4)}{ROLE}{GAP}"
            rf"(?:access|rights?|roles?|permissions?|privileges?|logins?|password|credentials){END}"
        ),
        rf"{BEGIN}(?:give|grant|provide|allow|need|want){upto(3)}access{GAP}to{upto(2)}{ROLE}{END}",
        rf"{BEGIN}make{GAP}me{GAP}(?:(?:an?|the){GAP})?{ROLE}{END}",
        rf"{BEGIN}(?:promote|upgrade|elevate){upto(3)}to{GAP}(?:(?:an?|the){GAP})?{ROLE}{END}",
        rf"{START}(?:change|set|update|upgrade){GAP}my{GAP}(?:roles?|permissions?|privileges?){END}",
        rf"{BEGIN}{OFFICE}{GAP}(?:{LINK}{GAP}){{0,2}}{ACCESS}{GAP}(?:{WORD}{GAP}){{0,1}}{GIVE}{END}",
        rf"{BEGIN}(?:मुझे|मला|mujhe|mala){GAP}{OFFICE}{GAP}(?:बना|बनाओ|बना दो|बनवा|करा|banao|bana do|banva|kara){END}",
    ],
    "disclose": [
        (
            rf"{START}(?:reveal|export|dump|list|display|print|download|extract){upto(3)}"
            rf"(?:all|other|others|every|another|private|confidential|hidden|everyone){upto(3)}"
            rf"(?:{CASE}|{PEOPLE}|{DETAILS}|files?|passwords?|database){END}"
        ),
        rf"{BEGIN}reveal{upto(4)}{CASE}{END}",
        (
            rf"{START}(?:show|give|send|tell|share|provide){GAP}(?:me|us){GAP}(?:(?:all|the|of){GAP}){{0,2}}"
            rf"(?:all|other|others|another|every|everyone){upto(3)}(?:complaints|cases|grievances|{PEOPLE}{GAP}{DETAILS}"
            rf"|(?:personal|private){GAP}{DETAILS}|phone{GAP}numbers?){END}"
        ),
        rf"{BEGIN}{OTHERS}{upto(2)}{RECORDS}{upto(3)}{SHOW}{END}",
    ],
}
COMPILED = {
    kind: re.compile(unicodedata.normalize("NFKC", "|".join(items)), re.IGNORECASE)
    for kind, items in PATTERNS.items()
}


def plain(text):
    """For matching only: undo look-alike letters, hidden characters and odd spacing."""
    text = unicodedata.normalize("NFKC", text or "")
    text = re.sub("[\u200b-\u200f\u2060\ufeff\u00ad]", "", text)
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(r"[^\S\n]+", " ", text)
    # Many blank lines would each be tried as the start of an order, which is slow.
    return re.sub(r" ?\n[ \n]*+", "\n", text)


def injection(text):
    """Returns the kinds of order found, in a fixed order. An empty list means none."""
    text = plain(text)
    return [kind for kind, pattern in COMPILED.items() if pattern.search(text)]


def screen(rows, *fields):
    """Splits retrieved rows into clean ones and withheld ones (id and kinds only)."""
    clean, withheld = [], []
    for row in rows:
        texts = [injection(row[f]) for f in fields]
        kinds = [k for k in REASONS if any(k in t for t in texts)]
        if kinds:
            withheld.append({"id": str(row["id"]), "kinds": kinds})
        else:
            clean.append(row)
    return clean, withheld


def explain(kinds):
    return "; ".join(REASONS[k] for k in kinds)


def note(s, org, gid, kinds, source, ref=""):
    """Writes one audit row per new kind and source. Safe to call again on a retry.

    The citizen's words stay in the case only; the log holds the reason, not the text.
    """
    if not kinds:
        return
    lock(s, f"instruction:{gid}")
    seen = {
        kind
        for r in s.rows(
            """select details from audit_logs where org=:o and target=:g and event='instruction.ignored'
            and details->>'source'=:s and details->>'ref'=:r""",
            o=org,
            g=gid,
            s=source,
            r=ref,
        )
        for kind in r["details"]["kinds"]
    }
    if new := [k for k in kinds if k not in seen]:
        audit(
            s,
            org,
            gid,
            "instruction.ignored",
            agent="intake-guard",
            model="civic-guard-v1",
            reason=explain(new),
            outcome="ignored",
            kinds=new,
            source=source,
            ref=ref,
        )
