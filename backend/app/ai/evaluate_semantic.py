"""Measure the category cutoff on synthetic labelled complaints.

Calls the embedding provider with synthetic text only. Never reads or writes the database.
"""

import json
import math
import time
from pathlib import Path

from app.ai import providers
from app.ai.classification import accepted
from app.catalog import read
from app.core.config import settings

EXAMPLES = Path(__file__).parents[3] / "datasets/category_examples.json"
CUTOFFS = [(t, m) for t in (0.82, 0.78, 0.75, 0.72, 0.70, 0.68) for m in (0.08, 0.05)]


def embed(text):
    for _ in range(8):
        try:
            value = providers.embed(text, [])
            size = math.hypot(*value)
            return [x / size for x in value]
        except providers.Unavailable:
            time.sleep(15)  # The provider limit is counted per minute.
    raise SystemExit("The embedding provider is unavailable")


def compare(labels, vector):
    scores = [
        {"code": code, "score": sum(a * b for a, b in zip(label, vector, strict=True))}
        for code, label in labels.items()
    ]
    return sorted(scores, key=lambda x: (-x["score"], x["code"]))[:2]


def tally(results, protected):
    """Count outcomes at the current cutoff. Only protected as ordinary is a safety failure."""
    ordinary = [(e, h) for e, h in results if e["category"] and e["category"] not in protected]
    routed = [(e, h[0]["code"]) for e, h in results if accepted(h)]
    return {
        "ordinary": len(ordinary),
        "accepted": sum(e["category"] == code for e, code in routed if code not in protected),
        "wrong": sum(e["category"] != code for e, code in routed),
        "protected_as_ordinary": sum(
            e["category"] in protected and code not in protected for e, code in routed
        ),
    }


def evaluate():
    _, _, master, _ = read()
    protected = {c for c, m in master.items() if m["sensitive"] or m["identity_hiding"]}
    labels = {c: embed(m["category"] + " / " + m["subcategory"]) for c, m in master.items()}
    examples = json.loads(EXAMPLES.read_text(encoding="utf-8"))
    results = [(e, compare(labels, embed(e["text"]))) for e in examples]
    for settings.category_threshold, settings.category_margin in CUTOFFS:
        cutoff = {"threshold": settings.category_threshold, "margin": settings.category_margin}
        print(json.dumps(cutoff | tally(results, protected)))


if __name__ == "__main__":
    evaluate()
