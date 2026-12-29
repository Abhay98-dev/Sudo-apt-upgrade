"""Opt-in live evaluation of synthetic queries. Requires indexed synthetic history."""

import json
from collections import Counter, defaultdict
from pathlib import Path

from app.ai.providers import analyze, embed
from app.ai.retrieval import search
from app.core.database import db, settings
from app.modules.common import sensitive
from app.seed import categories


def evaluate():
    matrix = defaultdict(Counter)
    correct = Counter()
    expected = Counter()
    predicted = Counter()
    hits = queries = routes = 0
    for lang, text, label in json.loads(
        Path("../datasets/evaluation.json").read_text(encoding="utf-8")
    ):
        category = "SENSITIVE"
        if not sensitive(text):
            result = analyze(text, list(categories), [])
            category = "SENSITIVE" if result.sensitivity_flags else result.category
        matrix[lang][label + " -> " + category] += 1
        expected[label] += 1
        predicted[category] += 1
        correct[label] += int(category == label)
        routes += int(
            categories.get(label, (label,))[0] == categories.get(category, (category,))[0]
        )
        if label not in ("UNKNOWN", "SENSITIVE"):
            v = embed(text, [])
            with db() as s:
                ranked = search(s, settings.org_id, category, v)["history"]
            hits += int(category == label and len(ranked) > 0)
            queries += 1
    print(
        json.dumps(
            {
                "data": "SYNTHETIC unreviewed",
                "n": expected.total(),
                "matrix": matrix,
                "macro_f1": sum(2 * correct[c] / (expected[c] + predicted[c]) for c in expected)
                / len(expected),
                "department_agreement": routes / expected.total(),
                "category_hit_at_5": hits / queries,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    evaluate()
