import re
from functools import lru_cache
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter
from langgraph.graph import END, START, StateGraph
from pydantic import Field

from app.ai import guard, providers
from app.ai.classification import examples_for, rank, suggest
from app.ai.roman import romanized
from app.ai.telemetry import span
from app.catalog import rules
from app.core.auth import DB, User
from app.core.config import settings
from app.modules import cases
from app.modules.common import check, mask, read_master, sensitive
from app.modules.privacy import note
from app.modules.schemas import Input, Submit

router = APIRouter(prefix="/api/v1")

# Match a reported condition, not just the word for waste. Missed pickups
# and dumped waste have different policies and deadlines.
DUMPED_WASTE = re.compile(
    r"कचरा\s+(?:टाकला|टाकलेला|टाकण्यात आला|टाकतात|फेकला|फेकलेला|फेंका गया|डाला गया|"
    r"(?P<accumulated>साचला|साचलेला|पडला|पडलेला|जमा झाला))"
    r"(?=$|[\s,।.!?])(?!\s+(?:नाही|नहीं))"
)

# The same conditions typed in Latin letters, the way most people write Marathi
# and Hindi on a phone. A leading lookahead asks for the context that keeps a
# word honest: "gadde" is also a mattress, and a drain pipe is not water supply.
NO = r"(?:na+hi\w*|nhi)"
WASTE = r"\b(?:kacha?ra|koo?da|kuda)"
DRAIN = r"\b(?:gatar\w*|gutter|na+l(?:a|i|e|ya\w*)|drain(?:age)?(?:\s?line)?)"
ROMAN = [
    (re.compile(pattern), phrase)
    for pattern, phrase in [
        (r"\bkhadd(?:a|e|y[a-z]+)\b", "potholes damaged roads"),
        (
            r"^(?=.*\b(?:sadak\w*|roads?|rast\w+|gall?i)\b).*\bgaddh?[ae]\b",
            "potholes damaged roads",
        ),
        (
            (
                rf"\bpa+ni\s+(?:(?:yet|yeta|aa?l[aei])\s+{NO}"
                rf"|{NO}\s+(?:aa?\s*(?:ra?h[aie]|t[ai])|aa?ya)\b)"
            ),
            "irregular water supply",
        ),
        (r"\bpa+ni\s*pur[av]+tha\s+(?:band|aniyamit)\b", "irregular water supply"),
        (
            rf"{WASTE}\s+(?:{NO}\s+uth\w+|uth\w+\s+{NO}|(?:uch\w+|nela)\s+(?:ja+t\s+)?{NO})",
            "missed waste collection",
        ),
        (
            rf"\b(?:ghanta|kacha?ra)\s?gadi\s+(?:yet|aa?l[ie])\s+{NO}",
            "missed waste collection",
        ),
        (
            (
                rf"{WASTE}\s+(?:tak(?:la|lela|tat)|(?:ph|f)ek(?:la|lela|tat)|sach(?:la|lela)"
                rf"|pad(?:la|lela))\b(?!\s+{NO})"
            ),
            "open dumping / litter",
        ),
        (
            (
                rf"{WASTE}\s+(?:(?:(?:ph|f)e[en]?k\w*|dal\w*)\s+(?:gaya|diya|dete|jata|rahe|hain?)"
                r"|pada\s+(?:hua|hai))\b"
            ),
            "open dumping / litter",
        ),
        (
            (
                r"\b(?:street\s?lights?|path\s?div[ae])\s+"
                rf"(?:band|kharab|chalu\s+{NO}|lagat\s+{NO}|{NO}\s+jal\w*)"
            ),
            "streetlight not working",
        ),
        (
            (
                r"^(?=.*\b(?:pa+n[iy]\w*|water)\b)"
                r"(?!.*(?:drain|gatar|gutter|sewer|sewage|\bgas\b|\bna+l(?:a|i|e|ya\w*)\b))"
                r".*\bpipe(?:\s?line)?(?:\s+[a-z]+){0,2}?\s+"
                r"(?:fut(?:l\w*|[ai]|at|t[ae])|phu+t\w*|phoot\w*|tu+t\w*|toot\w*"
                r"|leak\w*|phat\w*|burst\w*)\b"
            ),
            "pipeline leakage",
        ),
        (rf"{DRAIN}\s+(?:tumb\w+|jam|chok\w*|block\w*|band)\b", "blocked drainage"),
    ]
]


def typed(text):
    """Catalog phrases for the conditions a Latin-letter report describes."""
    text = " ".join(text.lower().split())
    return list(dict.fromkeys(phrase for pattern, phrase in ROMAN if pattern.search(text)))


def named(text, label):
    """True when a Latin-letter report describes this one service without naming it."""
    wanted = set(re.findall(r"[a-z0-9]+", label.lower()))
    found = [set(re.findall(r"[a-z0-9]+", phrase)) for phrase in typed(text)]
    return found == [wanted] and not wanted <= set(re.findall(r"[a-z0-9]+", text.lower()))


class Turn(Input):
    allow_ai: bool = False
    report: Submit
    category: str | None = None
    taluka: str | None = Field(None, max_length=100)
    draft_id: UUID | None = None
    version: int = 0
    affected: int | None = Field(None, gt=0, le=10000000)


class Screening(Input):
    """What the portal would like to keep on the citizen's device."""

    text: str = Field(min_length=5, max_length=5000)
    details: str = Field("", max_length=1000)
    category: str | None = None
    sensitive: bool = False


class Draft(Input):
    language: str
    category: str | None
    taluka: str | None
    confidence: float = Field(ge=0, le=1)
    method: Literal["local", "semantic", "provider", "manual", "history"]
    sensitive: bool
    identity_hidden: bool
    missing: list[str]
    question: str
    revision: str | None
    affected: int | None
    normalized: str
    severity: str | None
    urgency: str | None
    sentiment: str | None
    conflict: bool = False
    classifier: str | None = None


class Confirmation(Input):
    version: int
    confirmed: Literal[True]


@lru_cache
def detector():
    from lingua import Language, LanguageDetectorBuilder

    return (
        LanguageDetectorBuilder.from_languages(Language.ENGLISH, Language.HINDI, Language.MARATHI)
        .with_low_accuracy_mode()
        .build()
    )


def language(text):
    if re.search("[ऀ-ॿ]", text) and re.search("[a-zA-Z]", text):
        return "mixed"
    # The detector reads Marathi and Hindi typed in Latin letters as English.
    if found := romanized(text):
        return found
    lang = detector().detect_language_of(text)
    return lang.iso_code_639_1.name.lower() if lang else "unknown"


def clean(text):
    from presidio_analyzer import Pattern, PatternRecognizer

    recognizer = PatternRecognizer(
        supported_entity="INDIAN_ID",
        patterns=[
            Pattern(
                "ID",
                r"(?i)\b(?:[a-z]{5}\d{4}[a-z]|(?<!GRV-)(?<!GRV-\d{4}-)\d{4}[- ]?\d{4}[- ]?\d{4})\b",
                0.9,
            )
        ],
    )
    for r in sorted(recognizer.analyze(text, entities=["INDIAN_ID"]), key=lambda x: -x.start):
        text = text[: r.start] + "[private]" + text[r.end :]
    return mask(" ".join(text.split()))


def intake(turn: Turn, master: dict, correlation=None, org=None, cache=None) -> Draft:
    from rapidfuzz.fuzz import token_set_ratio

    report = turn.report
    text = report.text.lower()
    # Normalize common service descriptions locally, while keeping the user's words.
    lookup = " ".join(text.split())
    for pattern, phrase in [
        (r"खड्डा|गड्ढा|pothole\b", "potholes damaged roads"),
        (r"पाणी पुरवठा अनियमित|पानी नहीं आ रहा|पाणी येत नाही", "irregular water supply"),
        (r"कचरा (नहीं उठाया|उचलला (जात )?नाही|नेला नाही)", "missed waste collection"),
        (DUMPED_WASTE, "open dumping / litter"),
        (r"स्ट्रीट लाइट बंद|पथदिवा बंद", "streetlight not working"),
    ]:
        lookup = re.sub(pattern, f" {phrase} ", lookup)
    # Adding the phrase scores the same as replacing the words with it.
    lookup += "".join(f" {phrase}" for phrase in typed(lookup))
    check(not turn.category or turn.category in master, "Unknown category", 422)
    areas = {a for m in master.values() for a in m["talukas"]}
    check(not turn.taluka or turn.taluka in areas, "Unknown taluka", 422)

    def screen(_):
        return {"language": language(text), "private": report.sensitive or sensitive(text)}

    def match(label):
        tokens = set(re.findall(r"[a-z0-9]+", label.lower()))
        words = set(re.findall(r"[a-z0-9]+", lookup))
        # A fragment of a multiword label is not a complete match.
        coverage = len(tokens & words) / len(tokens) if tokens else 1
        return min(coverage, token_set_ratio(lookup, label.lower()) / 100)

    def classify(state):
        scores = sorted(
            [(match(m["subcategory"]), k) for k, m in master.items()],
            reverse=True,
        )
        score, k = scores[0] if scores else (0, None)
        strong = score >= 0.78 and (len(scores) == 1 or score - scores[1][0] > 0.08)
        suspected = any(
            (master[key]["identity_hiding"] or master[key]["sensitive"]) and confidence > 0.55
            for confidence, key in scores
        )
        suggested = None
        flagged = False
        similarity = 0
        method = "local" if strong else "manual"
        classifier = None
        if org and master and not (state["private"] or suspected or turn.category or strong):
            candidate = suggest(clean(report.text), examples_for(org, master[k]["revision"]))
            if candidate in master:
                suggested = candidate
                method = "history"
        allowed = (
            not suggested
            and settings.ai_enabled
            and turn.allow_ai
            and master
            and not turn.category
            and not strong
            and not state["private"]
            and not suspected
        )
        if allowed and org and cache is not None:
            hit = rank(org, master[k]["revision"], clean(report.text)[:600], correlation, cache)
            if hit:
                suggested, similarity = hit
                method = "semantic"
                classifier = cache.get("classifier", settings.embedding_model)
        if allowed and not suggested:
            usage = []
            with span(correlation or uuid4(), "draft.classification", usage) as metadata:
                try:
                    answer = providers.analyze(
                        clean(report.text),
                        [f"{key}: {rule['subcategory']}" for key, rule in master.items()],
                        usage,
                    )
                    flagged = bool(answer.sensitivity_flags or sensitive(answer.summary))
                    candidate = answer.category.split(":")[0].strip()
                    if candidate in master and not answer.uncertain:
                        suggested = candidate
                        method = "provider"
                        classifier = usage[-1]["model"] if usage else None
                        # A report that instructs the system cannot raise its own score.
                        similarity = 0 if guard.injection(report.text) else answer.confidence
                except providers.Unavailable:
                    metadata["result"] = "manual"
        cat = turn.category or (k if strong else suggested)
        conflict = bool(strong and turn.category and turn.category != k)
        m = master.get(cat, {})
        areas_found = [a for a in areas if re.search(r"\b" + re.escape(a.lower()) + r"\b", text)]
        area = turn.taluka or (areas_found[0] if len(areas_found) == 1 else None)
        hidden = bool(
            state["private"]
            or suspected
            or flagged
            or m.get("identity_hiding")
            or (conflict and master[k]["identity_hiding"])
        )
        conflict = (
            conflict
            or len(areas_found) > 1
            or bool(areas_found and turn.taluka and turn.taluka not in areas_found)
        )
        if area and m and area not in m["talukas"]:
            conflict = True
        private = flagged or state["private"] or bool(m.get("sensitive")) or hidden
        missing = [key for key, value in [("category", cat), ("taluka", area)] if not value]
        locale = report.language_hint if report.language_hint != "auto" else state["language"]
        q = {
            "mr": "कोणती सेवा आणि कोणता तालुका?",
            "hi": "कौन सी सेवा और कौन सा तालुका?",
            "en": "Which service and taluka are affected?",
        }
        if len(missing) == 1:
            q = (
                {
                    "en": "Which service is affected?",
                    "mr": "कोणती सेवा बाधित झाली?",
                    "hi": "कौन सी सेवा प्रभावित है?",
                }
                if missing[0] == "category"
                else {
                    "en": "Which taluka is affected?",
                    "hi": "कौन सा तालुका प्रभावित है?",
                    "mr": "कोणता तालुका बाधित झाला?",
                }
            )
        urgent = bool(
            re.search(
                r"urgent|danger|immediate|fire\b|injur|electrocution|fatal|\blegal|disciplinary|court order|तातडी|तुरंत|खतरा|धोका|जखमी|आग लगी",
                text,
            )
        )
        affected = turn.affected
        if affected is None:
            numbers = re.findall(
                r"(?<![\d.,])([1-9]\d{0,6})\s*(?:people|residents|citizens|लोग|नागरिक|लोक)", text
            )
            if len(numbers) == 1:
                affected = int(numbers[0])
        return {
            "draft": Draft(
                language=state["language"],
                category=cat,
                taluka=area,
                # A label or embedding match is measured, and the model rates its own answer.
                # A citizen's pick or a history guess stays at 0, so a person checks it.
                confidence=score if cat == k and strong else similarity,
                sensitive=private,
                identity_hidden=hidden,
                missing=missing,
                question=q.get(locale, q["en"]) if missing else "",
                revision=m.get("revision"),
                affected=affected,
                method=method,
                classifier=classifier,
                normalized="" if private or hidden else clean(report.text),
                severity=m.get("default_priority"),
                urgency="urgent" if urgent else None,
                sentiment="distressed" if re.search("frustrated|angry|परेशान|त्रस्त", text) else None,
                conflict=conflict,
            )
        }

    graph = StateGraph(dict)
    graph.add_node("privacy_and_language", screen)
    graph.add_node("classify_and_clarify", classify)
    graph.add_edge(START, "privacy_and_language")
    graph.add_edge("privacy_and_language", "classify_and_clarify")
    graph.add_edge("classify_and_clarify", END)
    return graph.compile().invoke({"start": True})["draft"]


@router.get("/catalog")
def catalog(s: DB, user: User):
    return [
        {
            "code": k,
            "name": m["subcategory"],
            "talukas": m["talukas"],
            "protected": m["sensitive"] or m["identity_hiding"],
        }
        for k, m in rules(s, user.org).items()
    ]


@router.post("/drafts")
def draft(s: DB, user: User, turn: Turn):
    user.require("citizen")
    i = turn.draft_id or uuid4()
    asked = turn.allow_ai
    if turn.draft_id:
        previous = s.one(
            "select analysis from drafts where org=:o and owner_id=:u and id=:i and version=:v and gid is null",
            o=user.org,
            u=user.uid,
            i=i,
            v=turn.version,
        )
        check(previous, "Stale draft")
        # A previous turn may already contain protected information.
        if previous["analysis"]["identity_hidden"] or previous["analysis"]["sensitive"]:
            turn.report.sensitive = True
            turn.allow_ai = False
    master = rules(s, user.org)
    check(master, "No active catalog")
    s.rollback()
    with span(i, "intake") as trace:
        cache = {}
        result = intake(turn, master, i, user.org, cache)
        if result.sensitive or result.identity_hidden or not result.category:
            cache.clear()
        trace.update(missing=len(result.missing), language=result.language)
    args = {
        "o": user.org,
        "u": user.uid,
        "i": i,
        "b": turn.report.model_dump_json(),
        "d": result.model_dump_json(),
        "v": turn.version,
        "vec": str(cache["vector"]) if cache else None,
        "model": cache.get("space", providers.space()) if cache else None,
    }
    if turn.draft_id:
        row = s.one(
            "update drafts set embedding=cast(:vec as vector),embedding_model=:model,body=cast(:b as jsonb),analysis=cast(:d as jsonb),version=version+1 where org=:o and id=:i and owner_id=:u and version=:v and gid is null returning version",
            **args,
        )
    else:
        row = s.one(
            "insert into drafts(org,id,owner_id,embedding,embedding_model,body,analysis) values(:o,:i,:u,cast(:vec as vector),:model,cast(:b as jsonb),cast(:d as jsonb)) returning version",
            **args,
        )
    check(row, "Stale draft")
    # The ledger keeps what the citizen agreed to, even when a private report kept AI off.
    note(s, user.org, user.uid, "ai_processing", asked, turn.report.language_hint, reference=i)
    s.commit()
    return {"id": i, "version": row["version"], "analysis": result}


@router.post("/drafts/screen")
def screen_draft(s: DB, user: User, body: Screening):
    """Says whether a device may keep a report. Calls no AI service and stores nothing.

    A report without a known service is registered with the identity hidden, so until
    then nobody can say that it is safe to keep.
    """
    user.require("citizen")
    report = Submit(text=body.text, sensitive=body.sensitive or sensitive(body.details))
    result = intake(Turn(report=report, category=body.category), rules(s, user.org))
    private = result.sensitive or result.identity_hidden
    return {"private": private, "unsure": not private and not result.category}


@router.post("/drafts/{i}/confirm", status_code=201)
def confirm(s: DB, user: User, i: UUID, body: Confirmation):
    user.require("citizen")
    r = s.one(
        "select * from drafts where org=:o and owner_id=:u and id=:i for update",
        o=user.org,
        u=user.uid,
        i=i,
    )
    check(r, "Unknown draft", 404)
    check(r["version"] == body.version, "Draft changed")
    if r["gid"]:
        g = cases.get(s, user, r["gid"])
        note_orders(s, user, r)
        return cases.project(g, user)
    read_master(s, user.org)
    d = r["analysis"]
    if d["category"]:
        check(
            rules(s, user.org).get(d["category"], {}).get("revision") == d["revision"],
            "Master changed",
        )
    g = cases.submit(s, user, Submit.model_validate(r["body"]), str(i), draft=r)
    note_orders(s, user, dict(r, gid=g["id"]))
    return g


def note_orders(s, user, r):
    """Logs an order found in the report. A retry of the confirmation adds nothing new."""
    if kinds := guard.injection(r["body"]["text"]):
        guard.note(s, user.org, r["gid"], kinds, "complaint")
        s.commit()
